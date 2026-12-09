<div align="center">
  <img src="projects/SceneTurn/frontend/public/sceneturn/icon.svg" width="72" height="72" alt="SceneTurn 标志">
  <h1>SceneTurn</h1>
  <p><strong>让观众决定下一幕。</strong></p>
  <p>用自己的镜头制作互动影片。在故事转折处留下选择，观众打开网页，就能亲手决定故事的走向。</p>
  <p>
    <a href="https://sceneturn.ethan-g.online/zh-CN#trial"><strong>试玩《潮汐尽头》 ↗</strong></a>
    &nbsp;·&nbsp;
    <a href="#video-prompt">看马尔福项目的生成实测</a>
    &nbsp;·&nbsp;
    <a href="https://sceneturn.ethan-g.online/zh-CN/projects">进入创作台 ↗</a>
  </p>
  <a href="https://sceneturn.ethan-g.online/zh-CN#trial">
    <img src="projects/SceneTurn/frontend/public/sceneturn/tide.jpg" width="880" alt="《潮汐尽头》的海防站，点击进入试玩">
  </a>
</div>

## 把港口最后一份电力交给你

在《潮汐尽头》里，海水漫过控制台，备用电只够供一处。**点亮信标**，救援船才能看清进港的水路。**关闭闸门**，低地街区就能躲过涌潮。你会把电留给谁？

点击上方剧照，选择「开始试玩」，无需登录。看到结局后，点击「重新选择」，可以回到同一刻，看看另一个决定会带来什么。

![《潮汐尽头》网页播放器停在电力抉择处，画面上出现「点亮信标」和「关闭闸门」两个选项](projects/SceneTurn/frontend/public/sceneturn/home/player.webp)

<a name="video-prompt"></a>

## 一句话生成逐秒视频提示词

《马尔福》里，Vera 和 Evan 在黄昏沿着潮水线走。一个浪头涌上来，Vera 脚下一滑。Evan 伸手扶住她，她挣开，转身时却露出一点笑意。创作者在视频节点输入了这样一句话。

> 这是男女主和场景图，我现在要生成一个15秒的视频，主要就是在海边男女主沿着海边走，其中包含一个镜头是海浪过来女主踉跄了一下，男主去扶，抓住了胳膊，但女主假傲娇，挣开转身嘴角带笑

视频节点连接并选用了以下三张图。点击四角星，`sd25-pe` 让文字模型读取图片内容，为每张图写明本镜用途，并将动作拆成 **15 条、每条 1 秒的拍摄安排**。改写直接回填到节点原输入框。这次只把对白语言从中文改成英文，其余正文随三张图一起提交给 HappyWan。

| 图 1 · Vera 黄裙定妆 | 图 2 · Evan 衬衫定妆 | 图 3 · 黄昏海滩 |
| --- | --- | --- |
| ![Vera 的浅黄色服装、头肩特写和三面全身定妆](projects/SceneTurn/docs/readme/malfoy/vera-video-reference.jpg) | ![Evan 的眼镜、蓝灰衬衫和全身造型](projects/SceneTurn/docs/readme/malfoy/evan-video-reference.jpg) | ![有橙粉云层、湿沙反光与浪花的黄昏海滩参考图](projects/SceneTurn/docs/readme/malfoy/beach-video-reference.jpg) |

成稿先锁定三份资产，再写光线、表演和逐秒镜头。第 4–5 秒用低机位拍浪花漫过脚踝，第 7–8 秒用中近景拍手指托住上臂，第 12–13 秒用特写拍她转开后的笑意。末尾补上环境音、对白语言和字幕要求。[阅读实际提交的完整提示词](projects/SceneTurn/docs/readme/malfoy/video-prompt.txt) · [查看 sd25-pe 规则与示例](projects/SceneTurn/backend/app/services/prompts/sd25-pe/SKILL.md)

### HappyWan 与 Google Flow 成片

两条片段均取第 **1、5、9、13 秒**，按左上、右上、左下、右下排列。可以查看两位角色的造型、海滩光线，以及踉跄、扶稳和转身这几段动作在成片中的呈现。

| SceneTurn → HappyWan | Google Flow |
| --- | --- |
| [![HappyWan 成片按时间排列的四张截图](projects/SceneTurn/docs/readme/malfoy/happywan-frames.jpg)](projects/SceneTurn/docs/readme/malfoy/happywan.mp4?raw=1) | [![Google Flow 成片按时间排列的四张截图](projects/SceneTurn/docs/readme/malfoy/google-flow-frames.jpg)](projects/SceneTurn/docs/readme/malfoy/google-flow.mp4?raw=1) |
| **15.04 秒 · 854 × 480** · 逐秒提示词、三张参考图。[观看 MP4](projects/SceneTurn/docs/readme/malfoy/happywan.mp4?raw=1) | **14.93 秒 · 1920 × 1080** · 同题材的独立成片。[观看 MP4](projects/SceneTurn/docs/readme/malfoy/google-flow.mp4?raw=1) |

HappyWan 的任务记录可核对到提示词、参考图顺序和实际输出。Google Flow 只有成片，原提示词、参考图和模型版本未记录。两条片段用于观察画面与表演，无法单独衡量提示词带来的差异。

## 同一个 Vera，为什么会生成不同的角色图

| 个人 Codex · 直接生成 | 个人 Codex · 只要求全身三视图 |
| --- | --- |
| ![Vera 直接换装的图册，人物周围有标题、纹章和额外的服饰道具细节](projects/SceneTurn/docs/readme/malfoy/vera-codex-direct.jpg) | ![Vera 的正、侧、背三面全身图，画面没有头肩特写](projects/SceneTurn/docs/readme/malfoy/vera-three-views.jpg) |
| 这次直接用角色参考图做学院制服换装，背景和版式没有锁定。结果加入了标题、纹章和道具展示，像一张设定海报，取用统一的角色参考时还需要裁切。 | 指定中性影棚和三个全身角度后，轮廓、裙摆和鞋子更容易查看。头肩特写未写进任务，眼睛、脸型和皮肤细节在整张图上仍太小。 |

| 个人 Codex · 角色图规则 | 商汤 · 同份角色图提示词 |
| --- | --- |
| ![Vera 学院制服的头肩特写及同造型正、侧、背面全身视图](projects/SceneTurn/docs/readme/malfoy/vera-codex-sheet.jpg) | ![商汤依同份提示词生成的 Vera 学院制服角色设定图](projects/SceneTurn/docs/readme/malfoy/vera-sensetime-sheet.jpg) |
| 将「头肩特写 + 正侧背全身」写进同一张图的布局，统一背景、灯光、鞋底基线和配饰位置。 | 保留同一份提示词和参考图，直接查看两种模型分别如何处理脸型、肤色、发型和制服细节。 |

角色图锁定的是**干净的定妆环境**。拍摄海边场景时，再把定妆图和黄昏海滩分别连入视频节点，清楚区分人物外观与场景光线。[Vera 原始定妆参考](projects/SceneTurn/docs/readme/malfoy/vera-reference.jpg) · [查看角色图与其他创作规则](projects/SceneTurn/docs/设计参考/素材生成Skill/选型清单.md)

<details>
<summary>查看零参考图的肤色实验</summary>

给商汤输入脸型、体态、四视图和从原图提取的双颊色值，参考图数量为 **0**。这张实验图的肤色明度接近原图，仍偏红黄。色值能把「冷白」变成更具体的约束，验收时仍要看同一处肤色、脸型和饰品有没有变化。

![Vera 的零参考图文生图结果，含头肩特写和正侧背全身视图](projects/SceneTurn/docs/readme/malfoy/vera-textonly.jpg)

</details>

## 素材画布如何把它们接起来

```mermaid
flowchart LR
    A["脚本节点｜拆镜并写清动作"]
    B["角色图节点｜输出可复用定妆"]
    C["场景图或原图｜固定海滩与光线"]
    D["视频节点｜选参考图和时长"]
    E["四角星｜逐秒改写，回填正文"]
    F["生成箭头｜提交正文与参考图"]
    G["视频结果｜加入剪辑或场景时间线"]
    A --> D
    B --> D
    C --> D
    D --> E --> F --> G
```

在「素材 → 生成素材」打开手动画布。脚本节点可以拆镜，图片节点根据用途制作角色、场景、道具或分镜图。已有的原图可以直接接入节点。多图任务把选中的参考图连给视频节点。需要固定开头和结尾时，选择「首尾帧」，相邻镜头可以共用同一张边界图。多段视频进入「智能剪辑」后可以排列、裁切，再导出到画布或加入剧情场景。

### 在画布上分出两条路

把海防站设为开场，再把「点亮信标」和「关闭闸门」分别连到各自的下一幕。沿着画布上的线，就能从开场一路读到两个结局。也可以在「问问 AI」里连接本机 Codex，授权它按你的描述编排场景和分支。

![剧情画布上的海防站开场沿连线分成两条路线，各自通向一个结局](projects/SceneTurn/frontend/public/sceneturn/home/blueprint.webp)

### 决定观众何时可以选择

在场景时间线上排好镜头，再把「点亮信标」按钮放到观众需要作决定的时刻。需要紧迫感的场景还可以设置限时互动，为及时操作和错过时机的观众分别安排后续剧情。

![场景时间线选中了「点亮信标」按钮，右侧面板显示这次互动的设置](projects/SceneTurn/frontend/public/sceneturn/home/timeline.webp)

## 把影片交给观众

在编辑器点开「试玩」，亲自走一遍每条路线。满意后，选定一个版本发布到作品馆，还可以为它配上封面和先导片。观众凭链接就能观看和选择。之后继续修改草稿，观众打开的仍是你发布的那一版。

也可以导出**独立游戏包**，在浏览器中运行影片。需要换电脑接着创作时，导出**完整项目备份**，就能一起恢复场景、素材和编辑记录。

## 本地运行

<details>
<summary>展开安装和启动命令</summary>

需要 Node.js 24、Python 3.12、`uv` 和 FFmpeg。先在仓库根目录安装依赖并启动后端。

```bash
cd projects/SceneTurn
mkdir -p .intermediate/tmp .intermediate/cache
export TMPDIR="$PWD/.intermediate/tmp"
export XDG_CACHE_HOME="$PWD/.intermediate/cache"
uv venv backend/.venv --python 3.12
uv pip sync backend/requirements.txt --python backend/.venv/bin/python --cache-dir .intermediate/uv-cache
npm --prefix frontend ci --cache .intermediate/npm-cache
backend/.venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8310 --no-proxy-headers
```

在另一个终端从仓库根目录启动前端。

```bash
cd projects/SceneTurn/frontend
export TMPDIR="$PWD/../.intermediate/tmp"
export XDG_CACHE_HOME="$PWD/../.intermediate/cache"
npm run dev
```

打开 `http://127.0.0.1:3210/zh-CN/account` 注册并创建项目。

</details>

[项目指南与模型配置](projects/SceneTurn/README.md#本机启动) · [单机部署](projects/SceneTurn/deploy/standalone/README.md) · [MIT 许可证](LICENSE)
