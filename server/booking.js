import { isAdminUserId } from './admin.js';
import { pool } from './db.js';
import { currentUserId } from './token.js';

/**
 * 飞防预约订单：所有农户下的单存在同一张表，
 * 任何飞手打开工作台都能看到全部订单，接单状态实时共享。
 */

const MAX_LIMIT = 100;

// 订单字段：JOIN users 取农户 / 接单飞手昵称
const ORDER_FIELDS = `
  o.id,
  o.user_id,
  o.crop,
  o.area,
  o.unit_price,
  o.address,
  o.time_text,
  o.pilot_name,
  o.contact_name,
  o.phone,
  o.note,
  o.accepted,
  o.accepted_by,
  DATE_FORMAT(o.created_at, '%Y-%m-%d %H:%i:%s') AS created_at,
  DATE_FORMAT(o.accepted_at, '%Y-%m-%d %H:%i:%s') AS accepted_at,
  u.nickname  AS owner_name,
  au.nickname AS accepted_name
`;

const ORDER_FROM = `
  FROM booking_orders o
  JOIN users u ON u.id = o.user_id
  LEFT JOIN users au ON au.id = o.accepted_by
`;

const asyncHandler = (handler) => (req, res, next) =>
  Promise.resolve(handler(req, res, next)).catch(next);

/** 校验登录态，未登录抛 401 */
function requireUser(req) {
  const userId = currentUserId(req);
  if (userId <= 0) {
    const error = new Error('请先登录后再操作');
    error.status = 401;
    throw error;
  }
  return userId;
}

function badRequest(message) {
  const error = new Error(message);
  error.status = 400;
  return error;
}

function clip(value, max) {
  return typeof value === 'string' ? value.trim().slice(0, max) : '';
}

function parseId(value) {
  const id = Number.parseInt(value, 10);
  return Number.isInteger(id) && id > 0 ? id : 0;
}

/** 数据库行 → 客户端结构（驼峰字段，金额为数字） */
function toJson(row) {
  return {
    id: String(row.id),
    userId: row.user_id,
    ownerName: row.owner_name ?? '',
    crop: row.crop,
    area: Number(row.area),
    unitPrice: Number(row.unit_price),
    address: row.address,
    time: row.time_text,
    pilotName: row.pilot_name,
    contactName: row.contact_name,
    phone: row.phone,
    note: row.note ?? '',
    accepted: Boolean(row.accepted),
    acceptedByName: row.accepted_name ?? '',
    acceptedAt: row.accepted_at ?? '',
    createdAt: row.created_at ?? '',
  };
}

/** 校验并收敛下单/修改请求体 */
function parseOrderBody(body = {}) {
  const crop = clip(body.crop, 50);
  const address = clip(body.address, 200);
  const time = clip(body.time, 60);
  const pilotName = clip(body.pilotName, 50) || '平台派单';
  const contactName = clip(body.contactName, 50);
  const phone = clip(body.phone, 11);
  const note = clip(body.note, 200);
  const area = Number(body.area);
  const unitPrice = Number(body.unitPrice);

  if (!crop) throw badRequest('请填写作物类型');
  if (!Number.isFinite(area) || area <= 0 || area > 100000) {
    throw badRequest('请填写正确的作业面积');
  }
  if (!Number.isFinite(unitPrice) || unitPrice <= 0 || unitPrice > 100000) {
    throw badRequest('请填写正确的按亩单价');
  }
  if (!address) throw badRequest('请填写作业地点');
  if (!time) throw badRequest('请选择作业时间');
  if (!contactName) throw badRequest('请填写联系人');
  if (!/^1\d{10}$/.test(phone)) throw badRequest('请填写正确的 11 位手机号');

  return { crop, address, time, pilotName, contactName, phone, note, area, unitPrice };
}

/** 按 id 回查订单（含农户与接单人昵称） */
async function findOrder(id) {
  const [rows] = await pool.execute(
    `SELECT ${ORDER_FIELDS} ${ORDER_FROM} WHERE o.id = ?`,
    [id],
  );
  return rows.length > 0 ? toJson(rows[0]) : null;
}

// 飞手名册字段：姓名取账号昵称，已接单数实时统计
const PILOT_FIELDS = `
  pp.user_id,
  u.nickname,
  pp.real_name,
  pp.phone,
  pp.region,
  pp.drone_model,
  pp.price_per_mu,
  pp.years,
  pp.lat,
  pp.lng,
  (SELECT COUNT(*) FROM booking_orders o WHERE o.accepted_by = pp.user_id)
    AS done_count
`;

const PILOT_FROM = `
  FROM pilot_profiles pp
  JOIN users u ON u.id = pp.user_id
`;

/** 数据库行 → 飞手结构（农户端只拿到展示用字段，不含真实姓名） */
function toPilotJson(row, { self = false } = {}) {
  const data = {
    userId: row.user_id,
    nickname: row.nickname,
    region: row.region ?? '',
    droneModel: row.drone_model ?? '',
    pricePerMu: Number(row.price_per_mu),
    years: Number(row.years ?? 0),
    doneCount: Number(row.done_count ?? 0),
    // 飞手登记时的定位，用于农户端按距离排序；没定位时返回 null
    lat: row.lat == null ? null : Number(row.lat),
    lng: row.lng == null ? null : Number(row.lng),
  };
  if (self) {
    data.realName = row.real_name ?? '';
    data.phone = row.phone ?? '';
  }
  return data;
}

/** 按账号回查自己的飞手资料 */
async function findPilot(userId) {
  const [rows] = await pool.execute(
    `SELECT ${PILOT_FIELDS} ${PILOT_FROM} WHERE pp.user_id = ?`,
    [userId],
  );
  return rows.length > 0 ? toPilotJson(rows[0], { self: true }) : null;
}

/** 读取可选的定位坐标，非法或未传时返回 null（保留库里原值） */
function parseCoords(body = {}) {
  const lat = Number(body.lat);
  const lng = Number(body.lng);
  const valid =
    Number.isFinite(lat) &&
    Number.isFinite(lng) &&
    Math.abs(lat) <= 90 &&
    Math.abs(lng) <= 180 &&
    !(lat === 0 && lng === 0);
  return valid ? { lat, lng } : { lat: null, lng: null };
}

/** 校验飞手资料：区域与报价必填，机型与姓名选填 */
function parsePilotBody(body = {}) {
  const realName = clip(body.realName, 50);
  const region = clip(body.region, 100);
  const droneModel = clip(body.droneModel, 50);
  const phone = clip(body.phone, 11);
  const price = Number(body.pricePerMu);
  const years = Number(body.years ?? 0);
  const { lat, lng } = parseCoords(body);

  if (!region) throw badRequest('请填写服务区域');
  if (phone && !/^1\d{10}$/.test(phone)) {
    throw badRequest('请填写正确的 11 位手机号');
  }
  if (!Number.isFinite(price) || price <= 0 || price > 100000) {
    throw badRequest('请填写正确的每亩报价');
  }
  if (!Number.isInteger(years) || years < 0 || years > 80) {
    throw badRequest('请填写正确的从业年限');
  }
  return { realName, region, droneModel, phone, price, years, lat, lng };
}

export function registerBookingRoutes(app) {
  // 飞手名册：农户下单的「选择飞手」列表，来自真实登记过飞手资料的账号
  app.get(
    '/api/booking/pilots',
    asyncHandler(async (req, res) => {
      requireUser(req);
      const [rows] = await pool.execute(
        `SELECT ${PILOT_FIELDS} ${PILOT_FROM}
         ORDER BY done_count DESC, pp.updated_at DESC
         LIMIT 200`,
      );
      res.json({ items: rows.map((row) => toPilotJson(row)) });
    }),
  );

  // 登记为飞手：账号进入飞手工作台时调用，已登记则原样返回
  app.post(
    '/api/booking/pilot/register',
    asyncHandler(async (req, res) => {
      const userId = requireUser(req);
      await pool.execute(
        'INSERT IGNORE INTO pilot_profiles (user_id) VALUES (?)',
        [userId],
      );
      // 有定位就顺手补上，用于农户端按距离排序（已有坐标不覆盖）
      const { lat, lng } = parseCoords(req.body);
      if (lat != null) {
        await pool.execute(
          `UPDATE pilot_profiles SET lat = ?, lng = ?
            WHERE user_id = ? AND (lat IS NULL OR lng IS NULL)`,
          [lat, lng, userId],
        );
      }
      res.json({ profile: await findPilot(userId) });
    }),
  );

  // 我的飞手资料
  app.get(
    '/api/booking/pilot/profile',
    asyncHandler(async (req, res) => {
      const userId = requireUser(req);
      res.json({ profile: await findPilot(userId) });
    }),
  );

  // 保存飞手资料（登记 + 更新）
  app.put(
    '/api/booking/pilot/profile',
    asyncHandler(async (req, res) => {
      const userId = requireUser(req);
      const data = parsePilotBody(req.body);
      await pool.execute(
        `INSERT INTO pilot_profiles
           (user_id, real_name, phone, region, drone_model, price_per_mu, years, lat, lng)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
         ON DUPLICATE KEY UPDATE
           real_name = VALUES(real_name),
           phone = VALUES(phone),
           region = VALUES(region),
           drone_model = VALUES(drone_model),
           price_per_mu = VALUES(price_per_mu),
           years = VALUES(years),
           lat = COALESCE(VALUES(lat), lat),
           lng = COALESCE(VALUES(lng), lng)`,
        [
          userId,
          data.realName,
          data.phone,
          data.region,
          data.droneModel,
          data.price,
          data.years,
          data.lat,
          data.lng,
        ],
      );
      res.json({ profile: await findPilot(userId) });
    }),
  );

  // 全部订单：农户端只看自己的，飞手端能看到所有人下的单
  app.get(
    '/api/booking/orders',
    asyncHandler(async (req, res) => {
      requireUser(req);
      const raw = Number.parseInt(req.query.limit, 10);
      const limit = Number.isInteger(raw) && raw > 0 ? Math.min(raw, MAX_LIMIT) : MAX_LIMIT;
      const [rows] = await pool.execute(
        `SELECT ${ORDER_FIELDS} ${ORDER_FROM}
         ORDER BY o.created_at DESC, o.id DESC
         LIMIT ?`,
        [limit],
      );
      res.json({ items: rows.map(toJson) });
    }),
  );

  // 农户下单
  app.post(
    '/api/booking/orders',
    asyncHandler(async (req, res) => {
      const userId = requireUser(req);
      const data = parseOrderBody(req.body);
      const [result] = await pool.execute(
        `INSERT INTO booking_orders
           (user_id, crop, area, unit_price, address, time_text,
            pilot_name, contact_name, phone, note)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
        [
          userId,
          data.crop,
          data.area,
          data.unitPrice,
          data.address,
          data.time,
          data.pilotName,
          data.contactName,
          data.phone,
          data.note,
        ],
      );
      const order = await findOrder(result.insertId);
      res.status(201).json({ order });
    }),
  );

  // 农户修改自己的订单
  // 同时挂 PATCH 与 PUT：线上 Tomcat 代理（HttpURLConnection）不支持 PATCH，客户端走 PUT
  const updateOrder = asyncHandler(async (req, res) => {
    const userId = requireUser(req);
    const id = parseId(req.params.id);
    if (!id) return res.status(400).json({ error: '订单不存在' });

    const [rows] = await pool.execute(
      'SELECT user_id FROM booking_orders WHERE id = ?',
      [id],
    );
    if (rows.length === 0) return res.status(404).json({ error: '订单不存在' });
    if (rows[0].user_id !== userId) {
      return res.status(403).json({ error: '只能修改自己下的订单' });
    }

    const data = parseOrderBody(req.body);
    await pool.execute(
      `UPDATE booking_orders
          SET crop = ?, area = ?, unit_price = ?, address = ?, time_text = ?,
              pilot_name = ?, contact_name = ?, phone = ?, note = ?
        WHERE id = ?`,
      [
        data.crop,
        data.area,
        data.unitPrice,
        data.address,
        data.time,
        data.pilotName,
        data.contactName,
        data.phone,
        data.note,
        id,
      ],
    );
    res.json({ order: await findOrder(id) });
  });
  app.put('/api/booking/orders/:id', updateOrder);
  app.patch('/api/booking/orders/:id', updateOrder);

  // 农户删除自己的订单（管理员可删任意订单）
  app.delete(
    '/api/booking/orders/:id',
    asyncHandler(async (req, res) => {
      const userId = requireUser(req);
      const id = parseId(req.params.id);
      if (!id) return res.status(400).json({ error: '订单不存在' });

      const [rows] = await pool.execute(
        'SELECT user_id FROM booking_orders WHERE id = ?',
        [id],
      );
      if (rows.length === 0) return res.status(404).json({ error: '订单不存在' });
      if (rows[0].user_id !== userId && !isAdminUserId(userId)) {
        return res.status(403).json({ error: '只能删除自己下的订单' });
      }
      await pool.execute('DELETE FROM booking_orders WHERE id = ?', [id]);
      res.json({ ok: true });
    }),
  );

  // 飞手接单：先到先得，已被接走时返回 409
  app.post(
    '/api/booking/orders/:id/accept',
    asyncHandler(async (req, res) => {
      const userId = requireUser(req);
      const id = parseId(req.params.id);
      if (!id) return res.status(400).json({ error: '订单不存在' });

      const [result] = await pool.execute(
        `UPDATE booking_orders
            SET accepted = 1, accepted_by = ?, accepted_at = NOW()
          WHERE id = ? AND accepted = 0`,
        [userId, id],
      );
      if (result.affectedRows === 0) {
        const [rows] = await pool.execute(
          'SELECT id FROM booking_orders WHERE id = ?',
          [id],
        );
        if (rows.length === 0) return res.status(404).json({ error: '订单不存在' });
        return res.status(409).json({ error: '该订单已被其他飞手接单' });
      }
      res.json({ order: await findOrder(id) });
    }),
  );

  // 取消接单：接单飞手或下单农户本人可取消
  app.post(
    '/api/booking/orders/:id/cancel',
    asyncHandler(async (req, res) => {
      const userId = requireUser(req);
      const id = parseId(req.params.id);
      if (!id) return res.status(400).json({ error: '订单不存在' });

      const [rows] = await pool.execute(
        'SELECT user_id, accepted_by FROM booking_orders WHERE id = ?',
        [id],
      );
      if (rows.length === 0) return res.status(404).json({ error: '订单不存在' });
      const canCancel =
        rows[0].user_id === userId ||
        rows[0].accepted_by === userId ||
        isAdminUserId(userId);
      if (!canCancel) {
        return res.status(403).json({ error: '只能取消自己相关的订单' });
      }
      await pool.execute(
        `UPDATE booking_orders
            SET accepted = 0, accepted_by = NULL, accepted_at = NULL
          WHERE id = ?`,
        [id],
      );
      res.json({ order: await findOrder(id) });
    }),
  );
}
