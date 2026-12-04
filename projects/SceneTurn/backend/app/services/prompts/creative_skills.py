from app.services.prompts.realistic_skin import skin_reference


SKILL_RULES = {
    "realistic-skin": skin_reference("character"),
    "short-drama-novel-analyze": (
        "从给定原文提取事件、人物选择及其直接后果。每个关键转折附场次、章节或可回查的短原句，"
        "区分观众已知和角色已知的信息。分支分别记录实际结局。没有原文依据的改编想法单独标成建议。"
    ),
    "novel-outline": (
        "用原著事件或已定故事前提安排大纲。各集写出人物起点、引发行动的事件、选择、代价和结尾留下的问题，"
        "下一集承接上集的具体结果。遵守用户给定的集数与时长，只列当前改编实际用到的人物和地点。"
        "只要求大纲时到分集梗概为止。要求剧本时用大纲安排分场。"
    ),
    "short-drama-write": (
        "写分场剧本时给每场标明内外景、地点和时间。把动机表现为演员能完成的动作、停顿和有对象的对白。"
        "每句台词标记说话人，旁白和画外音分别注明。每场结尾写出改变了什么，选择分支从相同的入口状态出发。"
        "场尾逐项对照正文中的动作：人物哪一侧肢体接触了谁，哪只手仍然悬空，物件现在归谁。"
        "正文里尚未发生、已明确省略的动作在场尾仍维持原状态；场尾只写实际发生的变化。"
        "保留用户指定的原话与事实，改写只覆盖指定场次。"
    ),
    "short-drama-assets": (
        "依据已采用剧本为本岗位涉及的人物、地点或道具建立同名设定。区别跨场固定特征与本场可变状态，"
        "给换装、位置转移、破损等变化注明发生的场次或原因。只在变化后引用相应状态。"
    ),
    "novel-characters": (
        "从人物身份和出场行为确定可见外形。描述脸型、发际线、体态、服装剪裁材质和辨识物。"
        "原文未指定的美术选择归入设计建议。每位人物单独使用自己的特征，写明各视角必须保留的外观。"
    ),
    "novel-art": (
        "场景设定写明入口、固定陈设、地面材质与相对距离。光照或天气变体沿用原布局。"
        "道具设定写明人物如何使用、尺寸参照、结构、材料和当前开合或磨损状态。"
        "独立道具参考图用干净背景展现轮廓；剧情中的持握、遮挡和接触关系按本镜要求呈现。"
    ),
    "avd/scene": (
        "先固定空间方位、门窗地标、主光来源和地面特征，再为指定机位描述观察位置与朝向。"
        "反打时根据视线重算画面左右，地标仍处于同一实际位置。只有用户要求多个机位或宫格时才规划对应版面。"
    ),
    "scenario-multi-reference": (
        "为每张实际引用图片指明一项职责，例如人物身份、姿态、场景布局或照明，并写清保留的具体特征。"
        "风格或光线参考中的人物和道具应排除在借用范围外。按用户指定的用途解决参考间的冲突，"
        "把道具设定中已知的实物尺寸或与手指、手掌的比例传给分镜；微距图中的画面占比只用于该参考图。"
        "颜色是道具辨识依据且场景有明显色光时，先写参考物的固有色及能看清它的部位，再写环境光照在哪些位置。"
        "分别交代阴影、透光或反光部位，依实际材质取用；在可见的物面或边缘与参考图核对颜色。"
        "物件完全藏在掌心、衣袋等遮挡处时，只呈现可见的持握姿态或外部轮廓。"
        "只引用当前真实素材，编号和用途与提交顺序一致。"
    ),
    "character-refs": (
        "角色参考图以同一份已确认的人物正面全身图为各派生视角的共同依据。核对发型轮廓、服装接缝、"
        "配饰所属身体一侧和身材比例。还没有基准图时按当前要求编写定妆提示词，"
        "不能声称已取得该图。仅交付要求的视角与图数。"
    ),
    "toonflow/workflow": (
        "交付角色定妆图或角色设定图时，默认每人一张横向设定图。一张指输出文件数，一张图内可含多个视角。"
        "把人物资料中的原名和创作者明示的当前年龄放在【主体设定】开头，四个视角沿用同一个年龄。"
        "年龄未说明时省略，仅给出年龄段时沿用原称。改稿时删除旧稿中已被替换的年龄称谓、衣装及辨识物；"
        "各段只描述本次要画出的角色。"
        "在构图中写明：左侧约三分之一放主视角的头肩特写，默认正面，清楚展示五官和发际线；"
        "右侧从左到右并排正面、严格90°侧面、背面三个等高全身像，头顶至鞋底完整可见，脚底共用一条基线。"
        "所有视图属于同一人、同一造型，照明均匀，背景简洁。图像尺寸遵守已选设置。已有角色沿用用户选定的原图。"
        "用户明确指定单视图、某一机位的单幅肖像、具体动作、局部特写或其他版式时，照其要求构图。"
        "用于定妆的肤色只根据可见的角色参考图或创作者明确的设定描述。参考图中能辨认时，"
        "分别描述皮肤的相对明暗、冷暖与偏黄或偏红的底色、饱和度。比较光照相近的面颊与可见的颈肩或前臂，"
        "保留区域间实际色差，区分皮肤底色和主光、阴影或环境反光造成的偏色。遮挡或色光使某项无法辨认时省略该项。"
        "成稿中颜色始终跟随原来指定的部位；局部的冷暖、灰度和饱和度只约束该处。"
        "背景、衣料与整幅图的调色分别使用各自已有的设定，中性棚光保持中性。配饰只写资料已确定的佩戴位置。"
        "缺少参考和明确设定时保留肤色待定，不从眼色、发色或身份推断。"
    ),
    "short-drama-storyboard": (
        "逐镜写出观众获得的信息、这一刻切镜的原因、景别与机位。写清第一帧中人物站位和视线、"
        "中间发生的一次可辨动作、最后一帧中人物和道具到达的位置，以及对白或现场声出现的时点。"
        "相邻连续镜头承接动作和画面方向。把运动意图交给视频岗位，静帧只描述一个瞬间。"
    ),
    "scenario-storyboards": (
        "以单个已编号边界画面为绘制单位，复用已采用的角色与地点参考，"
        "按镜头表核对屏幕方向、视线和道具所在位置。前段尾帧同时作为后段首帧时共用同一画面。"
        "为首帧写作时先只取剧本起点，再逐项核对本镜动作之后才出现的表情、视线、间距、手势和道具状态；"
        "这些变化之前的状态才属于首帧。尾帧同样逐项核对哪些起始状态已经结束。"
        "用一个时刻可见的姿态和空间关系描述当前画面，把变化的过程交给视频。"
        "先按景别确定上下画框落在身体什么位置，再从角色、场地和剧情资料中选择画内部分。"
        "近景参考画面只沿用相应局部；发生在下画框之外的动作只用其画内反应来表现，所有提示词段落使用同一裁切。"
        "视线是表演重点时，写出眼睛、目标在画面中的位置与高低关系；"
        "同侧双人镜维持画面左右和拍摄侧，拍出两张脸或关键手位之间实际可读的视线。"
        "多人伸手时，为每只关键手指定所属人物、身体一侧及可见的肘腕连接；按衣袖和身体方位交代遮挡。"
        "逐人核对双手。只有另一名画内人物的手未参与动作时，才安排这位人物的闲置手。"
        "同一人双手持物或擦拭时只描写其左右两手及各自的动作。虚扶时保留掌指和目标轮廓之间的背景空隙。"
        "逐帧保留独立提示词，修订只改指定画面，拼图版式仅在明确要求时使用。"
    ),
    "short-drama-image-prompts": (
        "把本图采用的设定和参考职责整理为一份可独立提交的静态图片提示词。"
        "先交代主体、姿态与可见接触关系，再确定地点、构图、风格、光色、细节、避错要求和规格。"
        "同一张图只描述一个瞬间。局部改图明确变化区域和需要保留的部分。"
        "遵守当前图片条目、数量和输出结构。供用户确认的提示词内只保留可执行的画面描述。"
    ),
}

TASK_SKILLS = {
    "summary": ("short-drama-novel-analyze",),
    "character": ("short-drama-assets", "novel-characters", "character-refs", "toonflow/workflow", "realistic-skin"),
    "prop": ("short-drama-assets", "novel-art"),
    "scene": ("short-drama-assets", "novel-art", "avd/scene"),
    "plot": ("short-drama-storyboard", "scenario-storyboards"),
    "shot": ("short-drama-storyboard", "scenario-storyboards"),
}
IMAGE_TASKS = {"character", "prop", "scene", "plot", "shot", "image_prompt"}
CANVAS_IMAGE_TASKS = {"characterImage": "character", "propImage": "prop", "sceneImage": "scene", "shotImage": "shot"}
ROLE_TASKS = {"writer": "text", "character_designer": "character", "scene_designer": "scene", "storyboarder": "plot"}

REFERENCE_PRESERVATION = (
    "按用户指派的用途使用每张参考图。沿用已有角色时，脸型、肤色、眼睛、发色发型、服装、配饰和原画风是已有设定。"
    "只具体描述用户、已采用的文字设定或本次实际可见的图片能够证实的特征。没有提供具体外观的部分，"
    "在正文中直接指向相应参考图，例如“人物的脸、发型和服饰沿用参考图1”。设计建议只用于用户要求新设计的部分。"
    "已有角色的身份用其姓名和剧中的角色关系。年龄、年龄段、族裔、国籍只使用用户或已采用文字明示的信息；"
    "从参考图描述可见的肤色、发型和五官时，沿用原图即可。服装颜色、款式优先沿用本场已经采用的造型，"
    "当前镜头未换装时继续使用前镜已确定的衣装，角色外貌参考或环境图不能另定服装颜色。"
    "明确指定的换装、动作、表情、机位及场景变化依当前镜头执行。"
)


def creative_skill_prompt(task: str, instruction: str = "", reference_count: int = 0) -> str:
    task = CANVAS_IMAGE_TASKS.get(task, task)
    if task == "text":
        skills = []
        if any(term in instruction for term in ("原著", "原文改编", "小说改编", "改编小说", "拆解小说", "short-drama-novel-analyze")):
            skills.append("short-drama-novel-analyze")
        if any(term in instruction for term in ("大纲", "分集", "梗概", "novel-outline")):
            skills.append("novel-outline")
        if not skills or any(term in instruction for term in ("剧本", "写第", "写一场", "分场", "对白", "旁白", "short-drama-write")):
            skills.append("short-drama-write")
    else:
        skills = list(TASK_SKILLS.get(task, ()))
    if task in IMAGE_TASKS:
        if reference_count >= 2:
            skills.append("scenario-multi-reference")
        skills.append("short-drama-image-prompts")
    prompt = "".join(f"\n[{skill}] {SKILL_RULES[skill]}" for skill in skills)
    if task in IMAGE_TASKS and reference_count > 0:
        prompt += REFERENCE_PRESERVATION
    return prompt


def material_creative_skill_prompt(role: str, instruction: str, reference_count: int) -> str:
    return creative_skill_prompt(ROLE_TASKS.get(role, ""), instruction, reference_count)
