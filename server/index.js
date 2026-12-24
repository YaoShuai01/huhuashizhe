/**
 * 「护花使者」论坛后端主入口（Express + MySQL，默认端口 3000）
 *
 * 结构：
 * - /api/auth/*                账号注册、登录、改名（见 auth.js）
 * - /api/asr                   方言语音识别（见 asr.js）
 * - /api/uploads               图片 / 语音上传
 * - /api/posts、/api/replies   帖子、评论/语音评论、点赞、收藏、精选、删除
 * - /api/reports               投诉举报
 * - /api/messages              站内消息提醒（评论/点赞/收藏触发）
 *
 * 统一安全约定：
 * - 身份一律来自 Authorization: Bearer <token>（token.js 的 HMAC 令牌），
 *   请求体或查询参数里自称的 userId 不作为身份依据，避免越权
 * - 全部 SQL 使用占位符（pool.execute），不拼接用户输入，杜绝 SQL 注入
 * - 所有异步路由用 asyncHandler 包裹，异常交给文件末尾的统一错误处理中间件
 * - 启动时 ensureSchema() 幂等补齐新增字段，老库无需手工迁移
 */
import { randomUUID } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import express from 'express';

import authRouter from './auth.js';
import { isAdminUserId } from './admin.js';
import { findBannedWord } from './blocklist.js';
import { currentUserId } from './token.js';
import { registerAsrRoutes } from './asr.js';
import { registerBookingRoutes } from './booking.js';
import { pool } from './db.js';

const app = express();
// 图片以 base64 放在 JSON 里上传，最大 8MB 图片约 11MB，留出余量
app.use(express.json({ limit: '15mb' }));

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const UPLOAD_DIR = path.join(__dirname, 'uploads');
fs.mkdirSync(UPLOAD_DIR, { recursive: true });
app.use('/uploads', express.static(UPLOAD_DIR));

// 允许 Flutter Web 跨域调用本服务
app.use((req, res, next) => {
  res.set('Access-Control-Allow-Origin', '*');
  res.set('Access-Control-Allow-Headers', 'Content-Type');
  res.set('Access-Control-Allow-Methods', 'GET,POST,DELETE,OPTIONS');
  if (req.method === 'OPTIONS') return res.sendStatus(204);
  next();
});

app.use('/api/auth', authRouter);
// 方言语音识别：客户端上传 PCM，服务端调用讯飞转为普通话文字
registerAsrRoutes(app);
// 飞防预约订单：所有农户/飞手共享同一份订单
registerBookingRoutes(app);

// 帖子统一字段：列表、详情、发帖后回查都用这套，保证客户端拿到的结构一致。
// likes 冗余存在 posts 表（列表页不必聚合），reply_count 用子查询实时统计。
const POST_FIELDS = `
  p.id,
  p.section,
  p.title,
  p.content,
  p.images,
  p.tags,
  p.likes,
  p.featured,
  DATE_FORMAT(p.created_at, '%Y-%m-%d %H:%i:%s') AS created_at,
  u.id       AS author_id,
  u.nickname AS author,
  (SELECT COUNT(*) FROM replies r WHERE r.post_id = p.id) AS reply_count
`;

// 帖子基表：JOIN users 取作者昵称，改名后历史帖子会自动展示新昵称
const POST_FROM = `
  FROM posts p
  JOIN users u ON u.id = p.user_id
`;

// 评论字段：parent_author 用于前端展示「回复 @某人」
const REPLY_FIELDS = `
  r.id,
  r.post_id,
  r.parent_id,
  r.content,
  r.audio_url,
  r.audio_duration,
  DATE_FORMAT(r.created_at, '%Y-%m-%d %H:%i:%s') AS created_at,
  u.id       AS author_id,
  u.nickname AS author,
  pu.nickname AS parent_author
`;

// 评论基表：LEFT JOIN 父评论与父评论作者，顶层评论的 parent_* 为 NULL
const REPLY_FROM = `
  FROM replies r
  JOIN users u ON u.id = r.user_id
  LEFT JOIN replies pr ON pr.id = r.parent_id
  LEFT JOIN users pu ON pu.id = pr.user_id
`;

// 包装 async 路由：Express 4 不会自动捕获 Promise 内抛出的异常，
// 这里统一 catch 后交给 next()，最终落到文件末尾的错误处理中间件
const asyncHandler = (handler) => (req, res, next) =>
  Promise.resolve(handler(req, res, next)).catch(next);

/**
 * 取当前登录账号 id。令牌无效或缺失时直接 401，
 * 不再信任请求体 / 查询参数里自称的 userId。
 */
function requireUser(req) {
  const userId = currentUserId(req);
  if (userId <= 0) {
    const error = new Error('请先登录后再操作');
    error.status = 401;
    throw error;
  }
  return userId;
}

// 解析分页参数：非法或负数回退到默认值（注意 0 是合法值，表示从第一条开始）
function parsePositiveInt(value, fallback) {
  const n = Number.parseInt(value, 10);
  return Number.isInteger(n) && n >= 0 ? n : fallback;
}

// 数据库里保存的是 JSON 字符串，返回给客户端时还原成数组
function parseImages(value) {
  if (!value) return [];
  try {
    const arr = typeof value === 'string' ? JSON.parse(value) : value;
    if (!Array.isArray(arr)) return [];
    return arr
      .filter((url) => typeof url === 'string' && /^\/uploads\/[\w.-]+$/.test(url))
      .slice(0, 3);
  } catch {
    return [];
  }
}

// 只接受本服务上传接口生成的 /uploads/ 路径，非法时返回 null
function normalizeImages(value) {
  if (value == null) return [];
  if (!Array.isArray(value) || value.length > 3) return null;
  const result = [];
  for (const item of value) {
    if (typeof item !== 'string' || !/^\/uploads\/[\w.-]+$/.test(item)) {
      return null;
    }
    result.push(item);
  }
  return result;
}

// 统一把数据库行转成客户端结构：JSON 字段还原为数组，0/1 还原为布尔
function withParsedImages(row) {
  return {
    ...row,
    images: parseImages(row.images),
    tags: parseTags(row.tags),
    liked: Boolean(row.liked),
    favorited: Boolean(row.favorited),
    featured: Boolean(row.featured),
  };
}

// 数据库里保存的是 JSON 数组，返回给客户端时还原成 #标签
function parseTags(value) {
  if (!value) return [];
  try {
    const arr = typeof value === 'string' ? JSON.parse(value) : value;
    if (!Array.isArray(arr)) return [];
    return arr
      .filter((tag) => typeof tag === 'string' && tag.length > 0)
      .slice(0, 3);
  } catch {
    return [];
  }
}

// 标签去掉 # 前缀，去重后最多保留 3 个
function normalizeTags(value) {
  if (value == null) return [];
  if (!Array.isArray(value) || value.length > 3) return null;
  const result = [];
  for (const item of value) {
    if (typeof item !== 'string') return null;
    const tag = item.replace(/^#+/, '').trim();
    if (!tag || tag.length > 10) return null;
    if (!result.includes(tag)) result.push(tag);
  }
  return result;
}

// 消息正文只存摘要，避免超长
function clip(text, max = 120) {
  const value = String(text ?? '').trim();
  return value.length > max ? `${value.slice(0, max)}…` : value;
}

// 给帖子作者写一条消息提醒，自己的操作不提醒自己。
// 消息只是提醒，写入失败不能影响点赞 / 收藏 / 评论本身。
async function notifyPostAuthor({
  authorId,
  actorId,
  kind,
  postId,
  replyId = null,
  title,
  body,
}) {
  if (!authorId || authorId === actorId) return;
  try {
    // 点赞 / 收藏重复触发时不重复提醒（评论每次都提醒）
    if (kind !== 'reply') {
      const [exists] = await pool.execute(
        `SELECT id FROM forum_messages
         WHERE user_id = ? AND actor_id = ? AND kind = ? AND post_id = ?
         LIMIT 1`,
        [authorId, actorId, kind, postId],
      );
      if (exists.length > 0) return;
    }
    await pool.execute(
      `INSERT INTO forum_messages (user_id, actor_id, kind, post_id, reply_id, title, body)
       VALUES (?, ?, ?, ?, ?, ?, ?)`,
      [
        authorId,
        actorId,
        kind,
        postId,
        replyId,
        clip(title, 120),
        clip(body, 255),
      ],
    );
  } catch (error) {
    console.error('消息提醒写入失败:', error.message);
  }
}

const ALLOWED_IMAGE_EXT = new Set(['jpg', 'jpeg', 'png', 'webp']);
const ALLOWED_UPLOAD_EXT = new Set([...ALLOWED_IMAGE_EXT, 'wav']);
const MAX_IMAGE_BYTES = 8 * 1024 * 1024;
const MAX_AUDIO_BYTES = 10 * 1024 * 1024;

// POST /api/uploads
// body: { ext, data(base64) }，账号以令牌为准
// 为什么用 base64：客户端（Flutter Web/移动端）不必处理 multipart 表单。
// 安全约束：扩展名白名单（图片 + wav）、体积上限、落盘文件名由服务端 UUID 生成，
// 不采信客户端文件名，避免路径穿越与互相覆盖；返回值只暴露 /uploads/xxx 相对路径。
app.post(
  '/api/uploads',
  asyncHandler(async (req, res) => {
    const body = req.body ?? {};
    const userId = requireUser(req);
    const ext =
      typeof body.ext === 'string'
        ? body.ext.toLowerCase().replace(/^\./, '')
        : '';
    const data = typeof body.data === 'string' ? body.data : '';

    if (!ALLOWED_UPLOAD_EXT.has(ext)) {
      return res.status(400).json({ error: '仅支持 jpg/jpeg/png/webp 图片或 wav 音频' });
    }
    if (!data) {
      return res.status(400).json({ error: '文件数据不能为空' });
    }

    let buffer;
    try {
      buffer = Buffer.from(data, 'base64');
    } catch {
      return res.status(400).json({ error: '文件数据格式错误' });
    }
    if (buffer.length === 0) {
      return res.status(400).json({ error: '文件数据格式错误' });
    }
    const isAudio = ext === 'wav';
    if (buffer.length > (isAudio ? MAX_AUDIO_BYTES : MAX_IMAGE_BYTES)) {
      return res
        .status(400)
        .json({ error: isAudio ? '语音不能超过 60 秒' : '图片不能超过 8MB' });
    }

    const [users] = await pool.execute(
      'SELECT id FROM users WHERE id = ?',
      [userId],
    );
    if (users.length === 0) {
      return res.status(404).json({ error: '用户不存在' });
    }

    const fileName = `${randomUUID()}.${ext === 'jpeg' ? 'jpg' : ext}`;
    await fs.promises.writeFile(path.join(UPLOAD_DIR, fileName), buffer);
    res.status(201).json({ url: `/uploads/${fileName}` });
  }),
);

// GET /api/posts?section=农友留言区&limit=20&offset=0
// 携带令牌时顺带返回该账号的 liked / favorited，昵称与身份都以令牌为准
app.get(
  '/api/posts',
  asyncHandler(async (req, res) => {
    const section =
      typeof req.query.section === 'string' ? req.query.section.trim() : '';
      
    const limit = Math.min(parsePositiveInt(req.query.limit, 20) || 20, 100);
    const offset = parsePositiveInt(req.query.offset, 0);
    const authedUserId = currentUserId(req);
    const userId = authedUserId > 0 ? authedUserId : null;

    // 传入 userId 时顺带返回该用户是否点过赞 / 收藏过
    const userFields = userId
      ? `EXISTS(SELECT 1 FROM post_likes pl
                WHERE pl.post_id = p.id AND pl.user_id = ?) AS liked,
         EXISTS(SELECT 1 FROM post_favorites pf
                WHERE pf.post_id = p.id AND pf.user_id = ?) AS favorited`
      : '0 AS liked, 0 AS favorited';

    const where = section ? 'WHERE p.section = ?' : '';
    const params = userId ? [userId, userId] : [];
    if (section) params.push(section);
    params.push(limit, offset);

    // 全部走占位符，杜绝 SQL 注入；点赞量越高越靠前
    const [items] = await pool.execute(
      `SELECT ${POST_FIELDS}, ${userFields} ${POST_FROM} ${where}
       ORDER BY p.likes DESC, p.created_at DESC, p.id DESC
       LIMIT ? OFFSET ?`,
      params,
    );
    const [countRows] = await pool.execute(
      `SELECT COUNT(*) AS total FROM posts p ${where}`,
      section ? [section] : [],
    );

    res.json({
      total: countRows[0].total,
      limit,
      offset,
      items: items.map(withParsedImages),
    });
  }),
);

// POST /api/posts
// body: { section, title, content, images?: string[], tags?: string[] }，作者以令牌为准
app.post(
  '/api/posts',
  asyncHandler(async (req, res) => {
    const body = req.body ?? {};
    const userId = requireUser(req);
    const section = typeof body.section === 'string' ? body.section.trim() : '';
    const title = typeof body.title === 'string' ? body.title.trim() : '';
    const content = typeof body.content === 'string' ? body.content.trim() : '';
    const images = normalizeImages(body.images);
    const tags = normalizeTags(body.tags);

    if (!section || section.length > 50) {
      return res.status(400).json({ error: 'section 不能为空且不超过 50 字' });
    }
    if (!title || title.length > 120) {
      return res.status(400).json({ error: 'title 不能为空且不超过 120 字' });
    }
    if (!content || content.length > 5000) {
      return res.status(400).json({ error: 'content 不能为空且不超过 5000 字' });
    }
    if (images === null) {
      return res
        .status(400)
        .json({ error: 'images 最多 3 张且必须是已上传的图片地址' });
    }
    if (tags === null) {
      return res
        .status(400)
        .json({ error: 'tags 最多 3 个且每个不超过 10 个字' });
    }

    // 屏蔽词扫描放在入库前：命中直接拒稿，避免违规内容先落库再清理
    const bannedPostWord = findBannedWord(title, content, ...tags);
    if (bannedPostWord) {
      return res
        .status(400)
        .json({ error: `内容包含屏蔽词「${bannedPostWord}」` });
    }

    const [users] = await pool.execute(
      'SELECT id FROM users WHERE id = ?',
      [userId],
    );
    if (users.length === 0) {
      return res.status(404).json({ error: '用户不存在' });
    }

    // 发帖频率限制：同一账号 24 小时内最多 3 条
    const [recent] = await pool.execute(
      `SELECT COUNT(*) AS total FROM posts
       WHERE user_id = ? AND created_at >= DATE_SUB(NOW(), INTERVAL 24 HOUR)`,
      [userId],
    );
    if (Number(recent[0].total) >= 3) {
      return res.status(429).json({
        error: '发布太频繁了，24 小时内最多发布 3 条帖子，请稍后再试',
      });
    }

    const [result] = await pool.execute(
      'INSERT INTO posts (user_id, section, title, content, images, tags) VALUES (?, ?, ?, ?, ?, ?)',
      [
        userId,
        section,
        title,
        content,
        images.length > 0 ? JSON.stringify(images) : null,
        tags.length > 0 ? JSON.stringify(tags) : null,
      ],
    );

    const [rows] = await pool.execute(
      `SELECT ${POST_FIELDS} ${POST_FROM} WHERE p.id = ?`,
      [result.insertId],
    );

    res.status(201).json(withParsedImages(rows[0]));
  }),
);

// GET /api/posts/:id/replies
// 公开接口（不要求登录）：按时间正序返回全部评论，前端据此按楼层平铺并还原 @ 关系
app.get(
  '/api/posts/:id/replies',
  asyncHandler(async (req, res) => {
    const postId = Number(req.params.id);
    if (!Number.isInteger(postId) || postId <= 0) {
      return res.status(400).json({ error: '帖子 id 不合法' });
    }

    const [items] = await pool.execute(
      `SELECT ${REPLY_FIELDS} ${REPLY_FROM}
       WHERE r.post_id = ?
       ORDER BY r.created_at ASC, r.id ASC`,
      [postId],
    );

    res.json({ items });
  }),
);

// POST /api/posts/:id/replies
// body: { content, parentId?, audioUrl?, audioDuration? }，作者以令牌为准
// audioUrl/audioDuration 表示语音评论，content 为其转写文字（可为空）
app.post(
  '/api/posts/:id/replies',
  asyncHandler(async (req, res) => {
    const postId = Number(req.params.id);
    const body = req.body ?? {};
    const userId = requireUser(req);
    const content =
      typeof body.content === 'string' ? body.content.trim() : '';
    const parentId = body.parentId == null ? null : Number(body.parentId);
    const audioUrl =
      typeof body.audioUrl === 'string' ? body.audioUrl.trim() : '';
    const audioDuration = Number(body.audioDuration) || 0;

    if (!Number.isInteger(postId) || postId <= 0) {
      return res.status(400).json({ error: '帖子 id 不合法' });
    }
    if (content.length > 450) {
      return res.status(400).json({ error: '评论不能超过 450 字' });
    }
    if (!content && !audioUrl) {
      return res.status(400).json({ error: '评论内容不能为空' });
    }
    if (audioUrl && !/^\/uploads\/[\w.-]+\.wav$/.test(audioUrl)) {
      return res.status(400).json({ error: '语音地址不合法' });
    }
    if (audioUrl && (audioDuration <= 0 || audioDuration > 60000)) {
      return res.status(400).json({ error: '语音时长不合法' });
    }
    if (parentId != null && (!Number.isInteger(parentId) || parentId <= 0)) {
      return res.status(400).json({ error: '回复的评论 id 不合法' });
    }

    // 评论同样先过屏蔽词；纯语音评论没有转写文字时这里为空串，不会误判
    const bannedReplyWord = findBannedWord(content);
    if (bannedReplyWord) {
      return res
        .status(400)
        .json({ error: `内容包含屏蔽词「${bannedReplyWord}」` });
    }

    const [posts] = await pool.execute(
      'SELECT id, user_id, title FROM posts WHERE id = ?',
      [postId],
    );
    if (posts.length === 0) {
      return res.status(404).json({ error: '帖子不存在' });
    }

    const [users] = await pool.execute(
      'SELECT id, nickname FROM users WHERE id = ?',
      [userId],
    );
    if (users.length === 0) {
      return res.status(404).json({ error: '用户不存在' });
    }

    // 校验被回复的评论存在且属于同一帖子
    let parent = null;
    if (parentId != null) {
      const [parents] = await pool.execute(
        'SELECT id, post_id, user_id FROM replies WHERE id = ?',
        [parentId],
      );
      if (parents.length === 0) {
        return res.status(404).json({ error: '回复的评论不存在' });
      }
      if (Number(parents[0].post_id) !== postId) {
        return res.status(400).json({ error: '回复的评论不属于该帖子' });
      }
      parent = parents[0];
    }

    const [result] = await pool.execute(
      'INSERT INTO replies (post_id, user_id, parent_id, content, audio_url, audio_duration) VALUES (?, ?, ?, ?, ?, ?)',
      [postId, userId, parentId, content, audioUrl || null, audioUrl ? audioDuration : null],
    );

    // 评论后给帖子作者发一条消息提醒
    const preview = content || '[语音]';
    await notifyPostAuthor({
      authorId: posts[0].user_id,
      actorId: userId,
      kind: 'reply',
      postId,
      replyId: result.insertId,
      title: `${users[0].nickname} 评论了你的帖子`,
      body: `「${posts[0].title}」${preview}`,
    });

    // 回复的是别人的评论时，同时提醒被回复人
    if (parent && Number(parent.user_id) !== Number(posts[0].user_id)) {
      await notifyPostAuthor({
        authorId: parent.user_id,
        actorId: userId,
        kind: 'reply',
        postId,
        replyId: result.insertId,
        title: `${users[0].nickname} 回复了你的评论`,
        body: `「${posts[0].title}」${preview}`,
      });
    }

    const [rows] = await pool.execute(
      `SELECT ${REPLY_FIELDS} ${REPLY_FROM} WHERE r.id = ?`,
      [result.insertId],
    );

    res.status(201).json(rows[0]);
  }),
);

// POST /api/posts/:id/like
// body: { userId, liked: boolean }，liked 为目标状态，重复请求不会叠加
app.post(
  '/api/posts/:id/like',
  asyncHandler(async (req, res) => {
    const postId = Number(req.params.id);
    const userId = requireUser(req);
    const liked = req.body?.liked === true;

    if (!Number.isInteger(postId) || postId <= 0) {
      return res.status(400).json({ error: '帖子 id 不合法' });
    }

    const [posts] = await pool.execute(
      'SELECT id, user_id, title FROM posts WHERE id = ?',
      [postId],
    );
    if (posts.length === 0) {
      return res.status(404).json({ error: '帖子不存在' });
    }
    const [users] = await pool.execute(
      'SELECT id, nickname FROM users WHERE id = ?',
      [userId],
    );
    if (users.length === 0) {
      return res.status(404).json({ error: '用户不存在' });
    }

    if (liked) {
      await pool.execute(
        'INSERT IGNORE INTO post_likes (post_id, user_id) VALUES (?, ?)',
        [postId, userId],
      );
      await notifyPostAuthor({
        authorId: posts[0].user_id,
        actorId: userId,
        kind: 'like',
        postId,
        title: `${users[0].nickname} 赞了你的帖子`,
        body: `「${posts[0].title}」`,
      });
    } else {
      await pool.execute(
        'DELETE FROM post_likes WHERE post_id = ? AND user_id = ?',
        [postId, userId],
      );
    }

    // 点赞数按明细 COUNT 重算后回写，而不是 likes+1/-1，避免重复点击或并发时计数漂移
    const [countRows] = await pool.execute(
      'SELECT COUNT(*) AS total FROM post_likes WHERE post_id = ?',
      [postId],
    );
    await pool.execute('UPDATE posts SET likes = ? WHERE id = ?', [
      countRows[0].total,
      postId,
    ]);

    res.json({ liked, likes: countRows[0].total });
  }),
);

// POST /api/posts/:id/favorite
// body: { favorited: boolean }，账号以令牌为准
app.post(
  '/api/posts/:id/favorite',
  asyncHandler(async (req, res) => {
    const postId = Number(req.params.id);
    const userId = requireUser(req);
    const favorited = req.body?.favorited === true;

    if (!Number.isInteger(postId) || postId <= 0) {
      return res.status(400).json({ error: '帖子 id 不合法' });
    }

    const [posts] = await pool.execute(
      'SELECT id, user_id, title FROM posts WHERE id = ?',
      [postId],
    );
    if (posts.length === 0) {
      return res.status(404).json({ error: '帖子不存在' });
    }
    const [users] = await pool.execute(
      'SELECT id, nickname FROM users WHERE id = ?',
      [userId],
    );
    if (users.length === 0) {
      return res.status(404).json({ error: '用户不存在' });
    }

    if (favorited) {
      await pool.execute(
        'INSERT IGNORE INTO post_favorites (post_id, user_id) VALUES (?, ?)',
        [postId, userId],
      );
      await notifyPostAuthor({
        authorId: posts[0].user_id,
        actorId: userId,
        kind: 'favorite',
        postId,
        title: `${users[0].nickname} 收藏了你的帖子`,
        body: `「${posts[0].title}」`,
      });
    } else {
      await pool.execute(
        'DELETE FROM post_favorites WHERE post_id = ? AND user_id = ?',
        [postId, userId],
      );
    }

    res.json({ favorited });
  }),
);

// POST /api/posts/:id/feature
// body: { featured: boolean }，仅管理员可设置精选，账号以令牌为准
app.post(
  '/api/posts/:id/feature',
  asyncHandler(async (req, res) => {
    const postId = Number(req.params.id);
    const userId = requireUser(req);
    const featured = req.body?.featured === true;

    if (!Number.isInteger(postId) || postId <= 0) {
      return res.status(400).json({ error: '帖子 id 不合法' });
    }

    const [posts] = await pool.execute(
      'SELECT id, user_id FROM posts WHERE id = ?',
      [postId],
    );
    if (posts.length === 0) {
      return res.status(404).json({ error: '帖子不存在' });
    }
    if (!isForumAdmin(userId)) {
      return res.status(403).json({ error: '只有管理员可以设置精选' });
    }

    await pool.execute('UPDATE posts SET featured = ? WHERE id = ?', [
      featured ? 1 : 0,
      postId,
    ]);

    res.json({ featured });
  }),
);

// 判断用户是否为论坛管理员（管理员可删除任意帖子与评论、设置精选）。
// 管理员名单写死在 admin.js，同步返回布尔值。
function isForumAdmin(userId) {
  return isAdminUserId(userId);
}

// DELETE /api/posts/:id，作者或管理员可删除，账号以令牌为准
app.delete(
  '/api/posts/:id',
  asyncHandler(async (req, res) => {
    const postId = Number(req.params.id);
    const userId = requireUser(req);

    if (!Number.isInteger(postId) || postId <= 0) {
      return res.status(400).json({ error: '帖子 id 不合法' });
    }

    const [posts] = await pool.execute(
      'SELECT id, user_id FROM posts WHERE id = ?',
      [postId],
    );
    if (posts.length === 0) {
      return res.status(404).json({ error: '帖子不存在' });
    }
    if (
      Number(posts[0].user_id) !== userId &&
      !(await isForumAdmin(userId))
    ) {
      return res.status(403).json({ error: '只能删除自己的帖子' });
    }

    // 评论、点赞、收藏随外键级联删除
    await pool.execute('DELETE FROM posts WHERE id = ?', [postId]);
    res.json({ deleted: true });
  }),
);

// DELETE /api/replies/:id，作者或管理员可删除，账号以令牌为准
app.delete(
  '/api/replies/:id',
  asyncHandler(async (req, res) => {
    const replyId = Number(req.params.id);
    const userId = requireUser(req);

    if (!Number.isInteger(replyId) || replyId <= 0) {
      return res.status(400).json({ error: '评论 id 不合法' });
    }

    const [rows] = await pool.execute(
      'SELECT id, user_id FROM replies WHERE id = ?',
      [replyId],
    );
    if (rows.length === 0) {
      return res.status(404).json({ error: '评论不存在' });
    }
    if (
      Number(rows[0].user_id) !== userId &&
      !(await isForumAdmin(userId))
    ) {
      return res.status(403).json({ error: '只能删除自己的评论' });
    }

    // 回复该评论的内容随外键级联删除
    await pool.execute('DELETE FROM replies WHERE id = ?', [replyId]);
    res.json({ deleted: true });
  }),
);

// POST /api/reports
// body: { targetType: 'post' | 'reply', targetId, reason }，投诉人账号以令牌为准
app.post(
  '/api/reports',
  asyncHandler(async (req, res) => {
    const body = req.body ?? {};
    const userId = requireUser(req);
    const targetType = body.targetType;
    const targetId = Number(body.targetId);
    const reason = typeof body.reason === 'string' ? body.reason.trim() : '';

    if (targetType !== 'post' && targetType !== 'reply') {
      return res.status(400).json({ error: '投诉类型不合法' });
    }
    if (!Number.isInteger(targetId) || targetId <= 0) {
      return res.status(400).json({ error: '投诉内容 id 不合法' });
    }
    if (!reason || reason.length > 50) {
      return res.status(400).json({ error: '请选择投诉原因' });
    }

    const [users] = await pool.execute(
      'SELECT id FROM users WHERE id = ?',
      [userId],
    );
    if (users.length === 0) {
      return res.status(404).json({ error: '用户不存在' });
    }

    // targetType 已限定为白名单，可安全拼表名
    const table = targetType === 'post' ? 'posts' : 'replies';
    const [targets] = await pool.execute(
      `SELECT id FROM ${table} WHERE id = ?`,
      [targetId],
    );
    if (targets.length === 0) {
      return res.status(404).json({ error: '投诉的内容不存在' });
    }

    // 同一用户对同一内容只保留一条投诉，重复提交时更新原因
    await pool.execute(
      `INSERT INTO reports (target_type, target_id, user_id, reason)
       VALUES (?, ?, ?, ?)
       ON DUPLICATE KEY UPDATE reason = VALUES(reason)`,
      [targetType, targetId, userId, reason],
    );

    res.status(201).json({ reported: true });
  }),
);

// GET /api/messages?limit=50，消息接收者以令牌为准
app.get(
  '/api/messages',
  asyncHandler(async (req, res) => {
    const userId = requireUser(req);
    const limit = Math.min(parsePositiveInt(req.query.limit, 50) || 50, 100);

    const [items] = await pool.execute(
      `SELECT id, kind, post_id, reply_id, title, body,
              DATE_FORMAT(created_at, '%Y-%m-%d %H:%i:%s') AS created_at,
              read_at
       FROM forum_messages
       WHERE user_id = ?
       ORDER BY created_at DESC, id DESC
       LIMIT ?`,
      [userId, limit],
    );

    res.json({
      items: items.map((item) => ({
        ...item,
        unread: item.read_at == null,
      })),
    });
  }),
);

// POST /api/messages/read
// body: { id? }，不带 id 表示全部已读；账号以令牌为准
app.post(
  '/api/messages/read',
  asyncHandler(async (req, res) => {
    const userId = requireUser(req);
    const rawId = req.body?.id;
    const messageId = rawId == null ? null : Number(rawId);

    if (messageId != null && (!Number.isInteger(messageId) || messageId <= 0)) {
      return res.status(400).json({ error: '消息 id 不合法' });
    }

    if (messageId == null) {
      await pool.execute(
        'UPDATE forum_messages SET read_at = NOW() WHERE user_id = ? AND read_at IS NULL',
        [userId],
      );
    } else {
      await pool.execute(
        'UPDATE forum_messages SET read_at = NOW() WHERE id = ? AND user_id = ? AND read_at IS NULL',
        [messageId, userId],
      );
    }

    res.json({ ok: true });
  }),
);

// 兜底路由：以上都没匹配到的路径统一返回 404 JSON，避免返回 HTML 让客户端解析失败
app.use((req, res) => {
  res.status(404).json({ error: '接口不存在' });
});

// 请求体 JSON 解析失败等错误统一返回 400
app.use((err, req, res, next) => {
  if (err?.type === 'entity.parse.failed') {
    return res.status(400).json({ error: '请求体不是合法的 JSON' });
  }
  if (err?.type === 'entity.too.large') {
    return res.status(413).json({ error: '图片过大，请重新选择后上传' });
  }
  // requireUser() 等业务校验抛出的 HTTP 错误
  if (err?.status && Number.isInteger(err.status)) {
    return res.status(err.status).json({ error: err.message });
  }
  console.error(err);
  res.status(500).json({ error: '服务器内部错误' });
});

// 启动时自动补齐新增字段，旧库无需手动执行迁移
async function ensureSchema() {
  await pool.query(`
    CREATE TABLE IF NOT EXISTS reports (
      id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
      target_type ENUM('post', 'reply') NOT NULL,
      target_id   BIGINT UNSIGNED NOT NULL,
      user_id     INT UNSIGNED    NOT NULL,
      reason      VARCHAR(50)     NOT NULL,
      created_at  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
      PRIMARY KEY (id),
      UNIQUE KEY uk_reports_user_target (user_id, target_type, target_id),
      KEY idx_reports_target (target_type, target_id),
      CONSTRAINT fk_reports_user FOREIGN KEY (user_id)
        REFERENCES users (id) ON DELETE CASCADE
    ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
      COMMENT = '投诉记录'
  `);

  const [columns] = await pool.query(
    `SELECT TABLE_NAME, COLUMN_NAME
       FROM information_schema.COLUMNS
      WHERE TABLE_SCHEMA = DATABASE()
        AND ((TABLE_NAME = 'posts' AND COLUMN_NAME IN ('featured', 'tags'))
          OR (TABLE_NAME = 'replies' AND COLUMN_NAME IN ('parent_id', 'audio_url', 'audio_duration'))
          OR (TABLE_NAME = 'forum_messages' AND COLUMN_NAME = 'reply_id'))`,
  );
  const existing = new Set(
    columns.map((column) => `${column.TABLE_NAME}.${column.COLUMN_NAME}`),
  );

  if (!existing.has('posts.featured')) {
    await pool.query(
      "ALTER TABLE posts ADD COLUMN featured TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否精选（推荐分区优先展示）' AFTER likes",
    );
  }
  if (!existing.has('posts.tags')) {
    await pool.query(
      "ALTER TABLE posts ADD COLUMN tags JSON DEFAULT NULL COMMENT '附加 #标签' AFTER images",
    );
  }
  if (!existing.has('replies.parent_id')) {
    await pool.query(
      "ALTER TABLE replies ADD COLUMN parent_id BIGINT UNSIGNED DEFAULT NULL COMMENT '回复的评论 id' AFTER user_id",
    );
    await pool.query(
      'ALTER TABLE replies ADD KEY idx_replies_parent (parent_id)',
    );
    await pool.query(
      'ALTER TABLE replies ADD CONSTRAINT fk_replies_parent FOREIGN KEY (parent_id) REFERENCES replies (id) ON DELETE CASCADE',
    );
  }
  if (!existing.has('replies.audio_url')) {
    await pool.query(
      "ALTER TABLE replies ADD COLUMN audio_url VARCHAR(255) DEFAULT NULL COMMENT '语音评论地址' AFTER content",
    );
  }
  if (!existing.has('replies.audio_duration')) {
    await pool.query(
      "ALTER TABLE replies ADD COLUMN audio_duration INT UNSIGNED DEFAULT NULL COMMENT '语音时长（毫秒）' AFTER audio_url",
    );
  }
  if (!existing.has('forum_messages.reply_id')) {
    await pool.query(
      "ALTER TABLE forum_messages ADD COLUMN reply_id BIGINT UNSIGNED DEFAULT NULL COMMENT '关联评论 id，用于消息跳转到具体楼层' AFTER post_id",
    );
  }

  // 飞手名册：老库可能没有这张表或没有定位列，启动时补齐
  await pool.query(`
    CREATE TABLE IF NOT EXISTS pilot_profiles (
      user_id      INT UNSIGNED  NOT NULL,
      real_name    VARCHAR(50)   NOT NULL DEFAULT '',
      phone        CHAR(11)      NOT NULL DEFAULT '',
      region       VARCHAR(100)  NOT NULL DEFAULT '',
      drone_model  VARCHAR(50)   NOT NULL DEFAULT '',
      price_per_mu DECIMAL(10, 2) NOT NULL DEFAULT 8.00,
      years        INT           NOT NULL DEFAULT 0,
      lat          DECIMAL(10, 7) DEFAULT NULL,
      lng          DECIMAL(10, 7) DEFAULT NULL,
      updated_at   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP
                                 ON UPDATE CURRENT_TIMESTAMP,
      PRIMARY KEY (user_id),
      KEY idx_pilot_updated (updated_at DESC),
      CONSTRAINT fk_pilot_user FOREIGN KEY (user_id)
        REFERENCES users (id) ON DELETE CASCADE
    ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
      COMMENT = '飞手名册'
  `);
  const [pilotColumns] = await pool.query(
    `SELECT COLUMN_NAME
       FROM information_schema.COLUMNS
      WHERE TABLE_SCHEMA = DATABASE()
        AND TABLE_NAME = 'pilot_profiles'
        AND COLUMN_NAME IN ('lat', 'lng')`,
  );
  const pilotExisting = new Set(pilotColumns.map((column) => column.COLUMN_NAME));
  if (!pilotExisting.has('lat')) {
    await pool.query(
      "ALTER TABLE pilot_profiles ADD COLUMN lat DECIMAL(10, 7) DEFAULT NULL COMMENT '登记定位纬度' AFTER years",
    );
  }
  if (!pilotExisting.has('lng')) {
    await pool.query(
      "ALTER TABLE pilot_profiles ADD COLUMN lng DECIMAL(10, 7) DEFAULT NULL COMMENT '登记定位经度' AFTER lat",
    );
  }
}

await ensureSchema().catch((error) => {
  console.error('数据库结构检查失败:', error);
});

const port = Number(process.env.PORT) || 3000;
app.listen(port, () => {
  console.log(`论坛后端已启动：http://localhost:${port}`);
});
