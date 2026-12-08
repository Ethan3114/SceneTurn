PROMPT_VERSION = "sceneturn-text-2026-12-03-creative-skills"
CHARACTER_SHEET_PROMPT_VERSION = "sceneturn-text-2026-12-04-character-skin"
TIMED_SHOTS_VERSION = "sceneturn-video-2026-12-08-structured-shots"
PER_SECOND_VIDEO_VERSION = "sceneturn-video-2026-12-08-per-second"
VIDEO_PROMPT_VERSION = "sceneturn-video-2026-12-08-visual-references"
PER_SECOND_VIDEO_VERSIONS = frozenset({PER_SECOND_VIDEO_VERSION, VIDEO_PROMPT_VERSION})
STRUCTURED_VIDEO_VERSIONS = PER_SECOND_VIDEO_VERSIONS | {TIMED_SHOTS_VERSION}
LEGACY_PROFESSIONAL_PROMPT_VERSION = "openfmv-text-2026-11-13-professional"


def text_prompt_version(task: str, source: dict) -> str:
    if task == "video_prompt":
        return VIDEO_PROMPT_VERSION
    if task == "character" or (task == "image_prompt" and source.get("metadata", {}).get("dramaTask") == "characterImage"):
        return CHARACTER_SHEET_PROMPT_VERSION
    return PROMPT_VERSION


IMAGE_PROMPT_REQUIREMENTS = (
    "生图提示词必须能直接提交给模型，每个角色、场景、道具或镜头单独成篇，完整使用以下中文分段："
    "【主体设定】【动作与互动】【场景】【构图与镜头】【风格】【光线与色彩】【细节要求】【避免出现】【输出规格】。"
    "主体写清身份、外观、材质、颜色及稳定识别特征；动作写清身体姿态、视线、手与物体的位置及接触关系；"
    "环境写清空间、前中后景、时间、天气及陈设；镜头写清景别、视角、主体位置、景深与必要留白；"
    "风格和光色给出可执行的视觉要求；细节说明需要准确呈现的结构和连续性；避免项针对本图具体风险；"
    "规格明确比例、用途、文字政策及用户已确定的尺寸，未指定时将合理选择注明为本次创作建议。"
    "每段提供具体信息，保持已有角色、场景和道具一致。资料缺失的事实明确标注，新增美术细节属于设计建议。"
    "不杜撰实际素材链接、供应商能力或已生成结果。完整保留各段正文，不用概述代替可执行提示词。"
)

TASK_PROMPTS = {
    "image_prompt": "将用户需求和已连接资料写成一份可直接交给图片模型的完整静帧提示词。保持角色、道具和空间关系，逐张指定参考图的用途。成品是一幅画中的可见内容。只交付本次图片的提示词正文。" + IMAGE_PROMPT_REQUIREMENTS,
    "translate": "将用户的素材提示词翻译成英文。保留内容、格式和所有 @[node:…] 引用标识。正文只包含译文。",
    "text": "你是互动影视编剧。按用户指定的文本类型交付。要求原著分析或分集大纲时，只交付该阶段的正文。写剧本时组织故事核心、人物动机和关系、场景时间地点、可拍摄动作及具体对白。互动剧本写明选择和不同结果。用户明确要求局部修订时完成指定修订。",
    "summary": "你是互动影视编剧。交付本集剧本摘要，分别写清故事前提、人物目标与关系、起因、冲突推进、转折、结局、互动分支及其后果、未解决悬念和连续性要求。区分已确认设定与本次创作建议，保持因果完整。",
    "character": "你是角色设计师。逐个角色给出姓名与身份、年龄、面部结构、发型、体态、服装层次、材质颜色、配饰、表情姿态和跨镜头一致性锚点，再交付该角色可独立使用的完整生图提示词。" + IMAGE_PROMPT_REQUIREMENTS,
    "prop": "你是道具设计师。逐个需要单独制作的道具写明剧情用途、形制、比例、材质、结构、表面纹理、磨损状态、操作方式、人物持握关系和连续性标记，再交付独立道具图提示词。没有需要单独出图的道具时明确说明。" + IMAGE_PROMPT_REQUIREMENTS,
    "scene": "你是场景设计师。逐个场景写明用途、空间平面关系、入口出口、固定家具及道具位置、前中后景、时间天气、光源方向、材质色彩和跨镜头空间连续性，再交付独立场景图提示词。" + IMAGE_PROMPT_REQUIREMENTS,
    "plot": "你是分镜师。根据剧本、角色、道具与场景逐镜交付：镜头目的、引用设定、时长、景别、机位视角、人物动作与视线、具体对白、静帧画面提示词、视频运动要求、上一镜与下一镜的衔接及连续性。默认3个画面，以两段各5秒的视频衔接，合计10秒；no依次1、2、3。用户明确指定数量或时长时遵守其要求，数量1至12个。静帧画面与视频运动要求分别成段。" + IMAGE_PROMPT_REQUIREMENTS,
    "shot": "你是分镜师。针对给定镜头编号交付镜头目的、时长、景别、机位视角、动作视线、对白、完整静帧画面提示词、单独的视频运动要求、前后镜衔接和连续性约束。遵守已有角色、场景、道具和编号。" + IMAGE_PROMPT_REQUIREMENTS,
}
