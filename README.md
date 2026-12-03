<div align="center">
  <img src="projects/SceneTurn/frontend/public/sceneturn/icon.svg" width="72" height="72" alt="SceneTurn 标志">
  <h1>SceneTurn</h1>
  <p><strong>让观众决定下一幕。</strong></p>
  <p>用自己的镜头制作互动影片。在故事转折处留下选择，观众打开网页，就能亲手决定故事的走向。</p>
  <p>
    <a href="https://sceneturn.ethan-g.online/zh-CN#trial"><strong>试玩《潮汐尽头》 ↗</strong></a>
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

### 准备镜头和声音

登录创作台，把拍好的视频、图片和声音导入项目。也可以在素材工作台放入一张海防站的参考图，告诉 AI 这个场景要发生什么，接着制作剧本、分镜图和视频。生成视频前，可以核对镜头的首尾画面和动作。

![素材工作台中，创作者选用海防站参考图，在对话框里填写生成要求](projects/SceneTurn/frontend/public/sceneturn/home/ai.webp)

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
