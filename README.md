<div align="center">
  <img src="projects/SceneTurn/frontend/public/sceneturn/icon.svg" width="72" height="72" alt="SceneTurn 标志">
  <h1>SceneTurn</h1>
  <p><strong>让观众决定下一幕。</strong></p>
  <p>用自己的镜头制作互动影片。在故事转折处留下选择，观众打开网页，就能亲手决定故事的走向。</p>
  <p>
    <a href="https://sceneturn.ethan-g.online/zh-CN#trial"><strong>试玩《潮汐尽头》 ↗</strong></a>
    &nbsp;·&nbsp;
    <a href="#在素材画布上做一段纸艺短片">看素材生成过程</a>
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

## 这样的互动影片怎么做

### 在素材画布上做一段纸艺短片

木桌上，一只红纸船慢慢折成蓝纸鹤，接着变成黄纸风车，最后收拢成绿纸盒。这段短片只用了四张生成图。相邻两个镜头共用一张图，就能把三个变化接起来。

登录创作台，打开项目里的 **素材 → 生成素材 → 手动编辑画布**。从一张卡片的右侧拖到另一张卡片的左侧，就能把前者的文字、图片或视频交给后者使用。下图是第一镜的画布，点击可以放大查看连线。

![第一镜的素材画布，脚本拆出的镜头文字连到图片和视频节点，纸船与纸鹤的画面也接入视频节点](projects/SceneTurn/docs/readme/materials/workflow-overview.webp)

#### 脚本节点 · 把动作拆成镜头

在「添加节点」里选择「脚本」。选择「剧本生成分镜脚本」，就能把故事梗概连到脚本生成器，再写下拆镜要求，例如「分成三个镜头，每镜两秒，标出起始画面和结束画面」。手头有角色图时，也可以从「角色生成分镜脚本」开始。

![左侧是纸艺故事梗概，连线右侧是脚本生成器和拆镜要求](projects/SceneTurn/docs/readme/materials/script-node.webp)

已经想好怎么拍，也可以点击「自己编写分镜脚本」。下面这张表按现有成片整理，第一镜写的是「红色纸船展开，折成一只蓝色纸鹤」，时长 2 秒，固定机位。接下来，图片节点要确定纸船和纸鹤各长什么样，视频节点要表现从船到鹤的折叠过程。

![纸艺分镜表，逐镜填写时长、画面和动作](projects/SceneTurn/docs/readme/materials/storyboard.webp)

#### 图片节点 · 给每个动作选定起点和终点

在分镜表的「准备资产」中勾选镜头，点击「生成分镜图」。画布会把这一镜的文字连到图片生成节点。还可以像下图一样接入参考图，要求模型保留折痕、木桌和侧光。想让 AI 润色画面要求时，点击四角星「改写提示词」，改写结果会填回同一个输入框，可以继续编辑。选好模型和图片规格后，点击向上箭头「生成图片」，就会使用框里的文字和已连接的参考图开始生成。已有合适的图片，也可以直接在分镜表中选用。

手动添加图片节点时，先在规格旁选择「角色图」「道具图」「场景图」或「分镜图」。例如，为纸鹤制作不同镜头共用的外观参考，选择「道具图」，再点击四角星按道具用途润色提示词。手动添加文本节点时，在模型旁选择「通用写作」、剧本创作、角色画像等用途。保存画布后，再次打开节点仍能看到所选用途和草稿。

![红纸船和蓝纸鹤两张参考图连到同一个图片节点，面板中显示缩略图、画面要求和生成设置](projects/SceneTurn/docs/readme/materials/image-node.webp)

![图片节点底部的四角星用于改写提示词，向上箭头用于生成图片](projects/SceneTurn/docs/readme/materials/image-actions.png)

| 第一镜首帧 | 第一镜尾帧／第二镜首帧 | 第二镜尾帧／第三镜首帧 | 第三镜尾帧 |
| --- | --- | --- | --- |
| ![木桌上的红色纸船](projects/SceneTurn/docs/readme/materials/frame-1.webp) | ![木桌上的蓝色纸鹤](projects/SceneTurn/docs/readme/materials/frame-2.webp) | ![木桌上的黄色纸风车](projects/SceneTurn/docs/readme/materials/frame-3.webp) | ![木桌上的绿色纸盒](projects/SceneTurn/docs/readme/materials/frame-4.webp) |

#### 视频节点 · 让两个画面之间发生变化

为各镜选好分镜图后，点击「分镜转视频」。第一镜的视频节点同时接收本镜动作说明、红纸船首帧和蓝纸鹤尾帧。选择「首尾帧」模式，点击四角星「改写视频提示词」，`sd25-pe` 会将改写结果填回输入框。也可以直接使用手写提示词。核对两张图的顺序、时长、分辨率和费用后，点击向上箭头「生成视频」提交。第二镜接着使用**同一张蓝纸鹤**作为首帧，所以前一镜停下的位置就是下一镜开始的位置。下图左边是第一镜播放到 1.1 秒时的画面，右边是这一镜的设置。

在多素材参考模式中，DeepSeek Flash 会收到每张图和对应编号，逐项写明画面内容及用途。人物姓名沿用创作者明确给出的对应关系。

素材工作台也能制作人物定妆图、场景图和道具图，每个镜头可以直接引用已选用的原图。[查看 15 套创作规则、适用环节与提示词示例](projects/SceneTurn/docs/设计参考/素材生成Skill/选型清单.md)

![视频生成节点显示首帧与尾帧参考，以及镜头文字和视频参数](projects/SceneTurn/docs/readme/materials/video-node.webp)

#### 成片 · 把三个镜头连起来

视频生成完成后，把三个视频结果按镜头顺序连到「智能剪辑」节点。打开「素材混剪」，可以逐段预览，调整顺序和裁切范围。确认后点击「导出到画布」，画布上就会出现一个可以直接播放和下载的成片节点。

![素材混剪窗口列出纸船、纸鹤和纸风车的三个镜头，播放器可预览选中的片段](projects/SceneTurn/docs/readme/materials/editing.webp)

这是从这次画布中导出的短片，全长约 **6 秒**。

![纸艺短片的实际生成画面，木桌上的红纸船依次变成蓝纸鹤、黄纸风车和绿纸盒](projects/SceneTurn/docs/readme/materials/finished-preview.webp)

[下载 720p 纸艺短片（MP4）](projects/SceneTurn/docs/readme/materials/finished.mp4?raw=1)

选中成片，点击「加入场景时间线」，就可以继续剪辑，或给它加上观众能按的按钮。

<details>
<summary>查看成片节点和「第一幕」的场景时间线</summary>

![画布中，三段视频接入智能剪辑节点，导出的成片在旁边播放](projects/SceneTurn/docs/readme/materials/output-node.webp)

![纸艺成片已加入第一幕的场景时间线，播放头停在 3.52 秒](projects/SceneTurn/docs/readme/materials/scene-timeline.webp)

</details>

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
