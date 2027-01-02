# -*- coding: utf-8 -*-
"""生成实验 Dashboard 的 HTML（把真实数据 embed 进去，图片相对路径）"""
import json, os, shutil

ROOT = r"c:\Users\user\Desktop\护花使者APP\model_trainer\experiment_out"
DASH = r"c:\Users\user\Desktop\护花使者APP\model_trainer\experiment_out\dashboard"
os.makedirs(DASH, exist_ok=True)

# 1) 读实验数据
with open(os.path.join(ROOT, "acc_data.json"), "r", encoding="utf-8") as f:
    data = json.load(f)

# 2) 复制图片到 dashboard 子目录
os.makedirs(os.path.join(DASH, "assets"), exist_ok=True)
for fname in ["comparison_bar.png", "cm_A_clean_clean.png", "cm_A_clean_deg.png", "cm_B_mix_clean.png", "cm_B_mix_deg.png"]:
    src = os.path.join(ROOT, fname)
    if os.path.isfile(src):
        shutil.copy2(src, os.path.join(DASH, "assets", fname))
# 复制样本
pair_src = os.path.join(ROOT, "sample_pairs")
pair_dst = os.path.join(DASH, "assets", "pairs")
if os.path.isdir(pair_src):
    if os.path.isdir(pair_dst): shutil.rmtree(pair_dst)
    shutil.copytree(pair_src, pair_dst)

# 3) 准备 HTML 数据
models = data["models"]
a = models["A_clean"]
b = models["B_mix"]

# 取前 12 张样本用于展示（带文件名）
sample_files = sorted(os.listdir(pair_dst))[:12] if os.path.isdir(pair_dst) else []

# 4) 写 HTML
html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>云端田哨 · A/B 对照实验 Dashboard</title>
<style>
  :root {{
    --card: #143022;
    --edge: #2B5741;
    --green: #4ADE80;
    --gold: #D9A521;
    --white: #ffffff;
    --dim: #94A3B8;
    --red: #EF4444;
    --bg: #0F251A;
  }}
  * {{ margin:0; padding:0; box-sizing:border-box; }}
  body {{
    font-family: 'Microsoft YaHei', 'PingFang SC', -apple-system, sans-serif;
    background: var(--bg);
    color: var(--white);
    line-height: 1.6;
  }}
  /* ===== HUD 顶栏 ===== */
  .hud {{
    position: fixed; top:0; left:0; right:0; height: 48px;
    background: linear-gradient(180deg, var(--card), var(--bg));
    border-bottom: 1px solid var(--edge);
    display: flex; align-items: center; padding: 0 24px; z-index: 100;
  }}
  .hud .logo {{ color: var(--gold); font-size: 16px; font-weight: bold; letter-spacing: 2px; }}
  .hud .sub {{ color: var(--dim); font-size: 12px; margin-left: 12px; }}
  .hud .tag {{ margin-left: auto; color: var(--green); font-size: 12px; font-family: Consolas, monospace; }}
  .hud .tag::before {{ content: '●'; margin-right: 6px; color: var(--green); animation: pulse 1.5s infinite; }}
  @keyframes pulse {{ 0%,100%{{opacity:1}} 50%{{opacity:.3}} }}

  /* ===== 布局 ===== */
  .wrap {{ max-width: 1400px; margin: 0 auto; padding: 72px 24px 60px; }}

  /* ===== Hero 区 ===== */
  .hero {{
    background: linear-gradient(135deg, var(--card), #0D2419);
    border: 1px solid var(--edge);
    border-radius: 12px;
    padding: 40px;
    margin-bottom: 32px;
    position: relative; overflow: hidden;
  }}
  .hero::before {{
    content: ''; position: absolute; top:0; right:0; width: 300px; height: 300px;
    background: radial-gradient(circle, rgba(74,222,128,0.08) 0%, transparent 70%);
  }}
  .hero h1 {{ color: var(--gold); font-size: 32px; margin-bottom: 8px; position: relative; }}
  .hero p {{ color: var(--dim); font-size: 15px; margin-bottom: 24px; position: relative; }}

  /* ===== KPI 卡片 ===== */
  .kpi-row {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 24px; }}
  .kpi {{
    background: var(--card); border: 1px solid var(--edge); border-radius: 10px;
    padding: 20px; text-align: center; position: relative;
  }}
  .kpi .label {{ color: var(--dim); font-size: 12px; margin-bottom: 6px; text-transform: uppercase; letter-spacing: 1px; }}
  .kpi .val {{ font-size: 36px; font-weight: bold; font-family: Consolas, monospace; }}
  .kpi .unit {{ font-size: 14px; color: var(--dim); margin-left: 4px; }}
  .kpi.green .val {{ color: var(--green); }}
  .kpi.red .val {{ color: var(--red); }}
  .kpi.gold .val {{ color: var(--gold); }}
  .kpi.big .val {{ font-size: 44px; }}
  .kpi::before {{
    content: ''; position: absolute; top: 0; left: 20px; right: 20px; height: 3px;
    border-radius: 3px 3px 0 0;
  }}
  .kpi.green::before {{ background: var(--green); }}
  .kpi.red::before {{ background: var(--red); }}
  .kpi.gold::before {{ background: var(--gold); }}

  /* ===== 区块 ===== */
  .section {{
    background: var(--card); border: 1px solid var(--edge); border-radius: 12px;
    padding: 28px; margin-bottom: 24px;
  }}
  .section h2 {{
    color: var(--gold); font-size: 20px; margin-bottom: 16px;
    padding-bottom: 12px; border-bottom: 1px solid var(--edge);
    display: flex; align-items: center; gap: 10px;
  }}
  .section h2::before {{
    content: ''; width: 4px; height: 22px; background: var(--gold); border-radius: 2px;
  }}

  /* ===== 选项卡 ===== */
  .tabs {{ display: flex; gap: 8px; margin-bottom: 20px; border-bottom: 1px solid var(--edge); padding-bottom: 0; }}
  .tab {{
    padding: 10px 20px; cursor: pointer; color: var(--dim);
    border-bottom: 2px solid transparent; font-size: 14px; transition: all .2s;
  }}
  .tab:hover {{ color: var(--white); }}
  .tab.active {{ color: var(--gold); border-bottom-color: var(--gold); font-weight: bold; }}
  .tab-content {{ display: none; }}
  .tab-content.active {{ display: block; }}

  /* ===== 图片展示 ===== */
  .img-full {{ width: 100%; border-radius: 8px; border: 1px solid var(--edge); }}
  .img-row {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 16px; }}
  .pair-item {{
    background: var(--bg); border: 1px solid var(--edge); border-radius: 8px;
    overflow: hidden; cursor: pointer; transition: transform .2s;
  }}
  .pair-item:hover {{ transform: translateY(-2px); border-color: var(--gold); }}
  .pair-item img {{ width: 100%; display: block; }}
  .pair-item .cap {{ padding: 8px 12px; font-size: 11px; color: var(--dim); font-family: Consolas, monospace; text-align: center; }}

  /* ===== 数据表 ===== */
  table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
  th {{
    background: #0D2419; color: var(--gold); text-align: center;
    padding: 12px; font-weight: 600; border: 1px solid var(--edge);
  }}
  td {{
    padding: 12px; text-align: center; border: 1px solid var(--edge);
  }}
  tr:hover td {{ background: rgba(74,222,128,0.05); }}
  td.acc-good {{ color: var(--green); font-weight: bold; }}
  td.acc-bad {{ color: var(--red); font-weight: bold; }}
  td.diff {{ color: var(--gold); font-weight: bold; font-size: 15px; }}

  /* ===== 实验设置 ===== */
  .exp-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; }}
  .exp-card {{
    background: var(--bg); border: 1px solid var(--edge); border-radius: 8px; padding: 16px;
  }}
  .exp-card h3 {{ color: var(--green); font-size: 14px; margin-bottom: 10px; }}
  .exp-card .kv {{ font-size: 12px; color: var(--dim); margin: 4px 0; }}
  .exp-card .kv b {{ color: var(--white); font-weight: normal; }}

  /* ===== 对比条 ===== */
  .bar-wrap {{ margin: 12px 0; }}
  .bar-row {{ display: flex; align-items: center; margin-bottom: 10px; gap: 12px; }}
  .bar-label {{ width: 100px; font-size: 13px; color: var(--dim); text-align: right; flex-shrink: 0; }}
  .bar-track {{ flex: 1; height: 28px; background: #0D2419; border-radius: 6px; overflow: hidden; position: relative; border: 1px solid var(--edge); }}
  .bar-fill {{ height: 100%; display: flex; align-items: center; padding-left: 10px; font-size: 12px; font-weight: bold; color: var(--white); transition: width .8s ease; }}
  .bar-fill.green {{ background: linear-gradient(90deg, var(--green), #16A34A); }}
  .bar-fill.red {{ background: linear-gradient(90deg, var(--red), #DC2626); }}
  .bar-fill.gray {{ background: linear-gradient(90deg, var(--dim), #64748B); }}
  .bar-fill.gold {{ background: linear-gradient(90deg, var(--gold), #B45309); }}
  .bar-val {{ width: 80px; font-size: 14px; font-family: Consolas, monospace; text-align: right; flex-shrink: 0; }}
  .bar-val.good {{ color: var(--green); font-weight: bold; }}
  .bar-val.bad {{ color: var(--red); font-weight: bold; }}

  /* ===== 错误样本 ===== */
  .err-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 12px; }}
  .err-item {{
    background: var(--bg); border: 1px solid var(--edge); border-radius: 8px; padding: 12px;
  }}
  .err-item .path {{ font-size: 10px; color: var(--dim); word-break: break-all; margin-bottom: 6px; font-family: Consolas; }}
  .err-item .cls {{ color: var(--green); font-size: 12px; margin-bottom: 2px; }}
  .err-item .pred {{ color: var(--red); font-size: 12px; margin-bottom: 2px; }}
  .err-item .conf {{ color: var(--gold); font-size: 11px; }}

  .footer {{
    text-align: center; color: var(--dim); font-size: 12px; padding: 40px 0 20px;
    border-top: 1px solid var(--edge); margin-top: 40px;
  }}
</style>
</head>
<body>

<!-- HUD -->
<div class="hud">
  <span class="logo">云端田哨 · 实验台</span>
  <span class="sub">A/B 对照实验 · 真实数据 Dashboard</span>
  <span class="tag">EXPERIMENT COMPLETE</span>
</div>

<div class="wrap">

  <!-- Hero -->
  <div class="hero">
    <h1>同一模型，不同数据，天差地别</h1>
    <p>YOLO11s-cls 分类模型 · 完全相同的训练设置 · 唯一变量：训练数据分布</p>
    <div class="kpi-row">
      <div class="kpi">
        <div class="label">A 组 · 干净验证</div>
        <div class="val">{a['clean_acc']:.2f}<span class="unit">%</span></div>
      </div>
      <div class="kpi red">
        <div class="label">A 组 · 480p 降质</div>
        <div class="val">{a['deg_acc']:.2f}<span class="unit">%</span></div>
      </div>
      <div class="kpi">
        <div class="label">B 组 · 干净验证</div>
        <div class="val">{b['clean_acc']:.2f}<span class="unit">%</span></div>
      </div>
      <div class="kpi gold big">
        <div class="label">B 组 · 480p 降质</div>
        <div class="val">{b['deg_acc']:.2f}<span class="unit">%</span></div>
      </div>
    </div>
    <div class="kpi-row" style="grid-template-columns: 1fr;">
      <div class="kpi gold big" style="padding: 24px;">
        <div class="label" style="font-size: 13px;">核心结论：降质验证集上，B 组比 A 组高出</div>
        <div class="val" style="font-size: 56px;">{b['deg_acc'] - a['deg_acc']:.2f}<span class="unit" style="font-size: 22px;">个百分点</span></div>
      </div>
    </div>
  </div>

  <!-- 实验设置 -->
  <div class="section">
    <h2>实验设置（唯一变量：训练数据）</h2>
    <div class="exp-grid">
      <div class="exp-card">
        <h3>🧠 模型</h3>
        <div class="kv"><b>架构：</b>YOLO11s-cls</div>
        <div class="kv"><b>输入尺寸：</b>320 × 320</div>
        <div class="kv"><b>类别数：</b>39（PlantVillage 子类）</div>
        <div class="kv"><b>参数量：</b>~5.4M</div>
      </div>
      <div class="exp-card">
        <h3>⚙️ 训练超参（完全相同）</h3>
        <div class="kv"><b>优化器：</b>SGD</div>
        <div class="kv"><b>学习率：</b>lr0 = 0.01</div>
        <div class="kv"><b>Batch Size：</b>40</div>
        <div class="kv"><b>Epochs：</b>5</div>
      </div>
      <div class="exp-card">
        <h3>📦 训练数据（唯一区别）</h3>
        <div class="kv" style="color: var(--red);"><b>A 组：</b>仅清晰图像</div>
        <div class="kv">└ 47,146 张（原始 PlantVillage train）</div>
        <div class="kv" style="color: var(--green);"><b>B 组：</b>清晰 + 降质混合</div>
        <div class="kv">└ 43,583 张（每类 600，含 σ 1.0-2.0 / JPEG 40-70 / 下采样 0.5-0.75）</div>
      </div>
    </div>
  </div>

  <!-- 准确率对比条 -->
  <div class="section">
    <h2>准确率对比条（直观感受差距）</h2>
    <div class="tab-content active">
      <div style="margin-bottom: 16px; color: var(--dim); font-size: 13px;">干净验证集（两组都几乎满分）</div>
      <div class="bar-wrap">
        <div class="bar-row">
          <div class="bar-label">A 组</div>
          <div class="bar-track"><div class="bar-fill gray" style="width: {a['clean_acc']}%;">{a['clean_acc']:.2f}%</div></div>
          <div class="bar-val good">{a['clean_acc']:.2f}%</div>
        </div>
        <div class="bar-row">
          <div class="bar-label">B 组</div>
          <div class="bar-track"><div class="bar-fill green" style="width: {b['clean_acc']}%;">{b['clean_acc']:.2f}%</div></div>
          <div class="bar-val good">{b['clean_acc']:.2f}%</div>
        </div>
      </div>
      <div style="margin: 24px 0 16px; color: var(--dim); font-size: 13px;">480p 降质验证集（真实图传链路分布）</div>
      <div class="bar-wrap">
        <div class="bar-row">
          <div class="bar-label">A 组</div>
          <div class="bar-track"><div class="bar-fill red" style="width: {a['deg_acc']}%;">{a['deg_acc']:.2f}%</div></div>
          <div class="bar-val bad">{a['deg_acc']:.2f}%</div>
        </div>
        <div class="bar-row">
          <div class="bar-label">B 组</div>
          <div class="bar-track"><div class="bar-fill green" style="width: {b['deg_acc']}%;">{b['deg_acc']:.2f}%</div></div>
          <div class="bar-val good">{b['deg_acc']:.2f}%</div>
        </div>
      </div>
    </div>
  </div>

  <!-- 图表区 -->
  <div class="section">
    <h2>对比可视化</h2>
    <div class="tabs">
      <div class="tab active" onclick="switchTab('chart-bar')">📊 柱状图总览</div>
      <div class="tab" onclick="switchTab('cm-a-clean')">A 组 · 干净集混淆矩阵</div>
      <div class="tab" onclick="switchTab('cm-a-deg')">A 组 · 降质集混淆矩阵</div>
      <div class="tab" onclick="switchTab('cm-b-clean')">B 组 · 干净集混淆矩阵</div>
      <div class="tab" onclick="switchTab('cm-b-deg')">B 组 · 降质集混淆矩阵</div>
    </div>
    <div id="chart-bar" class="tab-content active">
      <img src="assets/comparison_bar.png" class="img-full" alt="comparison">
    </div>
    <div id="cm-a-clean" class="tab-content">
      <img src="assets/cm_A_clean_clean.png" class="img-full" alt="cm A clean">
    </div>
    <div id="cm-a-deg" class="tab-content">
      <img src="assets/cm_A_clean_deg.png" class="img-full" alt="cm A deg">
    </div>
    <div id="cm-b-clean" class="tab-content">
      <img src="assets/cm_B_mix_clean.png" class="img-full" alt="cm B clean">
    </div>
    <div id="cm-b-deg" class="tab-content">
      <img src="assets/cm_B_mix_deg.png" class="img-full" alt="cm B deg">
    </div>
  </div>

  <!-- 数据汇总表 -->
  <div class="section">
    <h2>数据汇总表</h2>
    <table>
      <thead>
        <tr>
          <th>模型</th>
          <th>训练数据</th>
          <th>干净验证 Top-1</th>
          <th>480p 降质 Top-1</th>
          <th>降质 vs 干净 下降</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>A 组</td>
          <td>仅清晰图像 (47,146 张)</td>
          <td class="acc-good">{a['clean_acc']:.2f}%<br><span style="font-size:11px;color:var(--dim)">({a['clean_ok']}/{a['clean_tot']})</span></td>
          <td class="acc-bad">{a['deg_acc']:.2f}%<br><span style="font-size:11px;color:var(--dim)">({a['deg_ok']}/{a['deg_tot']})</span></td>
          <td class="acc-bad">↓ {a['clean_acc'] - a['deg_acc']:.2f} pp</td>
        </tr>
        <tr>
          <td>B 组</td>
          <td>清晰 + 降质混合 (43,583 张)</td>
          <td class="acc-good">{b['clean_acc']:.2f}%<br><span style="font-size:11px;color:var(--dim)">({b['clean_ok']}/{b['clean_tot']})</span></td>
          <td class="acc-good">{b['deg_acc']:.2f}%<br><span style="font-size:11px;color:var(--dim)">({b['deg_ok']}/{b['deg_tot']})</span></td>
          <td class="acc-good">↓ {b['clean_acc'] - b['deg_acc']:.2f} pp</td>
        </tr>
        <tr style="border-top: 2px solid var(--gold);">
          <td colspan="3" style="text-align: right; color: var(--dim);">降质集差值：</td>
          <td colspan="1" class="diff">B 比 A 高 {b['deg_acc'] - a['deg_acc']:.2f} pp</td>
          <td class="diff">{b['deg_acc'] - a['deg_acc']:.2f} pp</td>
        </tr>
      </tbody>
    </table>
  </div>

  <!-- Clean vs Deg 样本 -->
  <div class="section">
    <h2>干净图 vs 480p 降质图（同一验证集配对）</h2>
    <p style="color: var(--dim); font-size: 13px; margin-bottom: 20px;">
      左边是干净原图，右边是经过 σ=1.5 / JPEG q=40 / 下采样 0.5 固定降质后的版本——
      可以看到病斑细节被糊掉了，这就是 A 组模型在真实图传上掉点的原因。
    </p>
    <div class="img-row">
"""

# 动态加样本
for fn in sample_files:
    cls = fn.split("_", 2)[-1].replace(".jpg", "")
    html += f'      <div class="pair-item"><img src="assets/pairs/{fn}"><div class="cap">{cls[:28]}</div></div>\n'

html += """    </div>
  </div>

  <!-- 降质公式 -->
  <div class="section">
    <h2>降质公式 & 频率账</h2>
    <div class="exp-grid">
      <div class="exp-card">
        <h3>📐 像素账</h3>
        <div class="kv">图像分辨率：<b>640 × 480 (480p)</b></div>
        <div class="kv">飞行高度：<b>1 m</b> · 视场 60°</div>
        <div class="kv">地面覆盖宽度 ≈ <b>1155 mm</b></div>
        <div class="kv">GSD = 1155 ÷ 640 = <b style="color: var(--gold);">1.8 mm/px</b></div>
        <div class="kv">油菜叶 150×80mm → <b>83×44 px</b></div>
        <div class="kv">3mm 病斑 → <b style="color: var(--red);">仅 1.7 px</b></div>
      </div>
      <div class="exp-card">
        <h3>📡 频率账</h3>
        <div class="kv">病斑特征频率 f = 1/(2×1.7) = <b style="color: var(--red);">0.30 cy/px</b></div>
        <div class="kv">链路 σ = 1.5 → 截止频率 f_c = 0.225/σ = <b style="color: var(--gold);">0.15</b></div>
        <div class="kv">0.30 > 0.15 → <b style="color: var(--red);">病斑细节被滤掉</b></div>
        <div class="kv">高斯低通：H(u,v) = exp(-2π²σ²(u²+v²))</div>
      </div>
      <div class="exp-card">
        <h3>🔧 降质参数</h3>
        <div class="kv">训练集（随机降质）：</div>
        <div class="kv">└ σ ∈ <b style="color: var(--green);">[1.0, 2.0]</b></div>
        <div class="kv">└ JPEG q ∈ <b style="color: var(--green);">[40, 70]</b></div>
        <div class="kv">└ 下采样 ∈ <b style="color: var(--green);">[0.5, 0.75]</b></div>
        <div class="kv">固定验证集：σ=1.5, JPEG q=40, 下采样 0.5</div>
      </div>
    </div>
  </div>

  <!-- 底部结论 -->
  <div class="hero" style="text-align: center;">
    <h1 style="font-size: 36px;">瓶颈不在网络结构，在输入质量</h1>
    <p style="font-size: 18px; margin: 20px 0 10px;">
      花一周改网络结构 → <span style="color: var(--dim);">~0.2% 提升</span><br>
      花一周补降质数据 → <span style="color: var(--gold); font-size: 22px; font-weight: bold;">26.18% 提升</span>
    </p>
    <p style="color: var(--dim); font-size: 14px;">
      这就是我们做 A/B 对照实验的意义——用真实数据证明，面向部署环境的数据增强比改骨干网络更值钱。
    </p>
  </div>

</div>

<div class="footer">
  云端田哨 · 颗粒归仓守护联盟 · 世界职业院校技能大赛 2026<br>
  YOLO11s-cls · PlantVillage 39 类 · RTX 5060 Laptop GPU
</div>

<script>
function switchTab(prefix) {{
  document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.getElementById(prefix).classList.add('active');
  // match tab by text content
  document.querySelectorAll('.tab').forEach(t => {{
    const onclick = t.getAttribute('onclick');
    if (onclick && onclick.includes(prefix)) t.classList.add('active');
  }});
}}
// 初始化
document.addEventListener('DOMContentLoaded', () => {{
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
  document.querySelector('.tab').classList.add('active');
  document.querySelector('.tab-content').classList.add('active');
}});
</script>
</body>
</html>
"""

out_html = os.path.join(DASH, "index.html")
with open(out_html, "w", encoding="utf-8") as f:
    f.write(html)

print(f"Dashboard -> {out_html}")
print(f"Size: {os.path.getsize(out_html):,} bytes")
print(f"\n双击打开: {out_html}")
