package com.huhuashizhe.schedule.model;

/** POST /admin/broadcast 请求体：一键播报热更新文本 */
public class BroadcastRequest {
    /** 播报内容：点击播报按钮朗读；识别时固定播报这句 */
    public String text;
    /** 左上角显示：识别界面左上角标签显示这段文字（空 = 显示真实识别结果） */
    public String overlay;
}
