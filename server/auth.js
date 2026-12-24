/**
 * 论坛账号模块（挂载在 /api/auth）
 *
 * 设计要点：
 * - 登录号（8 位数字）由系统生成，用户只填昵称 + 密码，避免手机号/邮箱等个人信息
 * - 密码用 scrypt + 每账号随机盐存成 `salt:key`，校验用 timingSafeEqual 防时序攻击
 * - 登录成功后签发 HMAC 令牌（见 token.js），后续接口一律以令牌里的 uid 为准
 * - 登录/注册按 IP 做滑动窗口限流，防止 8 位登录号被在线撞库
 */
import { randomBytes, randomInt, scryptSync, timingSafeEqual } from 'node:crypto';

import { Router } from 'express';

import { pool } from './db.js';
import { isAdminUserId } from './admin.js';
import { issueToken, currentUserId } from './token.js';

const router = Router();

const NICKNAME_MIN = 1;
const NICKNAME_MAX = 6;
// 密码只做长度约束，不强制复杂度：面向植保队内部使用，优先保证好记
const PASSWORD_MIN = 6;
const PASSWORD_MAX = 32;
// 登录号固定 8 位纯数字，登录时先做格式校验，能在查库前挡掉大量垃圾请求
const LOGIN_ID_PATTERN = /^\d{8}$/;

/** 登录 / 注册限流：同一 IP 每分钟最多 8 次，防止 8 位登录号被在线撞库 */
const RATE_WINDOW_MS = 60_000;
const RATE_MAX = 8;
const rateBuckets = new Map();

// 内存滑动窗口计数器：ip -> 最近一分钟内的尝试时间戳数组。
// 只存在进程内存里，重启即清空；Map 超过 5000 个 key 时顺带清理过期桶，防止内存无限增长。
function allowAttempt(ip) {
  const now = Date.now();
  const key = ip || 'unknown';
  const hits = (rateBuckets.get(key) ?? []).filter(
    (at) => now - at < RATE_WINDOW_MS,
  );
  if (hits.length >= RATE_MAX) {
    rateBuckets.set(key, hits);
    return false;
  }
  hits.push(now);
  rateBuckets.set(key, hits);
  if (rateBuckets.size > 5000) {
    for (const [bucketKey, list] of rateBuckets) {
      if (list.every((at) => now - at >= RATE_WINDOW_MS)) {
        rateBuckets.delete(bucketKey);
      }
    }
  }
  return true;
}

/** 经本机反向代理（Tomcat /forum）时取 X-Forwarded-For，否则直连地址 */
function clientIp(req) {
  const remote = req.socket?.remoteAddress ?? '';
  const local = remote === '127.0.0.1' || remote === '::1' || remote === '::ffff:127.0.0.1';
  if (local) {
    const forwarded = req.headers['x-forwarded-for'];
    if (typeof forwarded === 'string' && forwarded.trim()) {
      return forwarded.split(',')[0].trim();
    }
  }
  return remote;
}

const asyncHandler = (handler) => (req, res, next) =>
  Promise.resolve(handler(req, res, next)).catch(next);

// 密码哈希：scrypt(密码, 16 字节随机盐, 64 字节输出)，存成 `salt:key` 两个十六进制串。
// 之所以带盐，是为了让相同密码在库里也是不同哈希，避免彩虹表与「撞库看谁密码一样」。
function hashPassword(password) {
  const salt = randomBytes(16).toString('hex');
  const key = scryptSync(password, salt, 64).toString('hex');
  return `${salt}:${key}`;
}

// 校验密码：用存储的盐重算哈希后做定时安全比较，
// 不能用 === 直接比字符串，否则比较耗时随匹配前缀变化，会被时序攻击逐步猜出。
function verifyPassword(password, stored) {
  if (!stored) return false;
  const [salt, key] = stored.split(':');
  if (!salt || !key) return false;
  const expected = Buffer.from(key, 'hex');
  const actual = scryptSync(password, salt, expected.length);
  return expected.length === actual.length && timingSafeEqual(expected, actual);
}

/** 系统生成 8 位数字登录号，如 30219845 */
function generateLoginId() {
  return String(randomInt(10000000, 100000000));
}

// 昵称长度校验：最多 6 个字（不强制下限），与 App 端输入框提示保持一致
function validNickname(nickname) {
  return nickname.length >= NICKNAME_MIN && nickname.length <= NICKNAME_MAX;
}

// 密码长度校验（只校验长度，不做字符集限制）
function validPassword(password) {
  return password.length >= PASSWORD_MIN && password.length <= PASSWORD_MAX;
}

// POST /api/auth/register  { nickname, password }
// 设置密码的同时，系统自动分配一个唯一登录号
// 响应：201 { id, loginId, nickname, isAdmin, token, expiresAt }
// 约束：昵称最多 6 字且唯一（uk_users_nickname）；密码 6-32 位；同 IP 每分钟限 8 次
router.post(
  '/register',
  asyncHandler(async (req, res) => {
    const nickname =
      typeof req.body?.nickname === 'string' ? req.body.nickname.trim() : '';
    const password =
      typeof req.body?.password === 'string' ? req.body.password : '';

    if (!validNickname(nickname)) {
      return res
        .status(400)
        .json({ error: '昵称最多 6 个字' });
    }
    if (!validPassword(password)) {
      return res
        .status(400)
        .json({ error: `密码需为 ${PASSWORD_MIN}-${PASSWORD_MAX} 位` });
    }
    if (!allowAttempt(clientIp(req))) {
      return res.status(429).json({ error: '操作太频繁，请稍后再试' });
    }

    const passwordHash = hashPassword(password);

    // 登录号随机生成，极小概率撞号时重试
    for (let attempt = 0; attempt < 5; attempt++) {
      const loginId = generateLoginId();
      try {
        const [result] = await pool.execute(
          'INSERT INTO users (login_id, nickname, password_hash) VALUES (?, ?, ?)',
          [loginId, nickname, passwordHash],
        );
        return res.status(201).json({
          id: result.insertId,
          loginId,
          nickname,
          isAdmin: isAdminUserId(result.insertId),
          ...issueToken(result.insertId),
        });
      } catch (error) {
        if (error?.code !== 'ER_DUP_ENTRY') throw error;
        if (String(error.message).includes('uk_users_nickname')) {
          return res.status(409).json({ error: '该昵称已被使用，请换一个' });
        }
        // 登录号冲突，换一个重试
      }
    }

    res.status(500).json({ error: '登录号生成失败，请重试' });
  }),
);

// POST /api/auth/login  { loginId, password }
// 响应：200 { id, loginId, nickname, isAdmin, token, expiresAt }
// 约束：登录号必须是 8 位数字；账号不存在与密码错误返回同一句提示；
//       同 IP 每分钟限 8 次，用限流抵消 8 位数字空间被暴力枚举的风险
router.post(
  '/login',
  asyncHandler(async (req, res) => {
    const loginId =
      typeof req.body?.loginId === 'string' ? req.body.loginId.trim() : '';
    const password =
      typeof req.body?.password === 'string' ? req.body.password : '';

    if (!LOGIN_ID_PATTERN.test(loginId) || !validPassword(password)) {
      return res.status(400).json({ error: '登录号或密码格式不正确' });
    }
    if (!allowAttempt(clientIp(req))) {
      return res.status(429).json({ error: '操作太频繁，请稍后再试' });
    }

    const [rows] = await pool.execute(
      'SELECT id, login_id, nickname, password_hash FROM users WHERE login_id = ?',
      [loginId],
    );
    const user = rows[0];

    // 统一提示，避免暴露登录号是否存在
    if (!user || !verifyPassword(password, user.password_hash)) {
      return res.status(401).json({ error: '登录号或密码错误' });
    }

    res.json({
      id: user.id,
      loginId: user.login_id,
      nickname: user.nickname,
      isAdmin: isAdminUserId(user.id),
      ...issueToken(user.id),
    });
  }),
);

// POST /api/auth/profile  { nickname }，昵称以令牌里的账号为准，禁止代改他人昵称
// 修改昵称：论坛帖子/评论查询时 JOIN users，历史内容会同步展示新昵称
// 注意：昵称有唯一索引，重复时返回 409
router.post(
  '/profile',
  asyncHandler(async (req, res) => {
    const userId = currentUserId(req);
    const nickname =
      typeof req.body?.nickname === 'string' ? req.body.nickname.trim() : '';

    if (userId <= 0) {
      return res.status(401).json({ error: '请先登录后再修改资料' });
    }
    if (!validNickname(nickname)) {
      return res
        .status(400)
        .json({ error: '昵称最多 6 个字' });
    }

    try {
      const [result] = await pool.execute(
        'UPDATE users SET nickname = ? WHERE id = ?',
        [nickname, userId],
      );
      // 昵称未变化时 affectedRows 也是 0，需再确认账号是否存在
      if (result.affectedRows === 0) {
        const [exists] = await pool.execute(
          'SELECT id FROM users WHERE id = ?',
          [userId],
        );
        if (exists.length === 0) {
          return res.status(404).json({ error: '账号不存在，请重新登录' });
        }
      }
      return res.json({ id: userId, nickname });
    } catch (error) {
      if (error?.code === 'ER_DUP_ENTRY') {
        return res.status(409).json({ error: '该昵称已被使用，请换一个' });
      }
      throw error;
    }
  }),
);

export default router;
