# ComfyUI-EncryptedPNG

在 ComfyUI 中把生成的图片以 **AES-256-GCM** 加密保存为 PNG / JPEG / WebP（`*.png.enc` / `*.jpg.enc` / `*.webp.enc`），并在节点里下拉选择、解密、预览；附带一个独立的本地解密脚本。

## 节点

| 节点 | 说明 |
|---|---|
| **Save Encrypted Image (AES-GCM)** | 输入 `IMAGE`，`format` 选 png / jpeg / webp，`quality` 控制 JPEG/WebP 质量（WebP 设 100 为无损），加密后写入 `output/<filename_prefix>_00001_.<ext>.enc`。可选把 prompt/workflow 元数据一起嵌入（PNG 用文本块，JPEG/WebP 用 EXIF，都在密文里）。可选在节点上显示预览（明文预览只写到 ComfyUI 的 `temp/`，重启即清空）。 |
| **Load Encrypted Image (AES-GCM)** | 下拉列出 `output/` 和 `input/` 下所有加密图片（新的在前），解密后按文件头自动识别真实格式。切换文件或点 **👁 preview** 即在节点内解密预览；**🔄 refresh file list** 无需重启刷新列表。输出 `image` / `mask` / `metadata`（嵌入元数据的 JSON）。 |

| **Save Encrypted Video (AES-GCM)** | 接 `VIDEO`，或接 `images`（+ 可选 `audio`）配合 `fps`。`format` 选 auto / mp4 / mkv / webm / mov，`codec` 选 auto / h264 / av1 / prores，加密后写入 `output/encrypted/video/ComfyUI_00001_.mp4.enc`。可嵌入工作流元数据，可选节点内预览。输出原样的 `VIDEO` 方便继续串联。 |
| **Load Encrypted Video (AES-GCM)** | 下拉列出所有 `*.mp4.enc / *.webm.enc / *.mkv.enc / *.mov.enc`。切换文件或点 **👁 preview** 在节点内播放解密后的视频；**🔄** 刷新列表。输出 `video`（VIDEO）、`fps`、`frame_count`。要拿到帧和音频，接 ComfyUI 自带的 **Get Video Components** 节点。 |

分类：`image/encryption`、`video/encryption`

视频节点依赖 ComfyUI 自带的 `comfy_api` 视频接口（较新的 ComfyUI 均有）；版本过旧时只加载图片节点，控制台会提示。

## 安装

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/BenjaminHernandez9794/ComfyUI-EncryptedPNG.git
pip install -r ComfyUI-EncryptedPNG/requirements.txt   # 仅 cryptography
```
重启 ComfyUI。

## 密码

- 两个节点的 `password` 默认值为 **`147258`**，开箱即用；正式使用建议改成自己的密码（默认值是公开的）。
- 节点 `password` 留空时，读取环境变量 **`ENCPNG_PASSWORD`**（推荐，避免密码写进工作流 JSON）。
- 填在节点里的密码会随工作流保存/分享，请注意。界面上密码会以 `•` 遮挡显示。

## 本地解密脚本

只依赖 `cryptography`，可单独拷走使用：

```bash
pip install cryptography
python decrypt_local.py image.jpg.enc                    # 生成同目录 image.jpg（按真实格式定扩展名）
python decrypt_local.py ComfyUI/output/encrypted -o ./plain   # 递归解密整个文件夹，保留子目录
ENCPNG_PASSWORD=xxx python decrypt_local.py a.png.enc b.mp4.enc -f   # -f 覆盖已存在文件；视频同样支持
```
未提供 `-p` 或环境变量时会提示输入密码，直接回车即用默认密码 `147258`。解密出的 PNG / WebP 若嵌入了工作流，可直接拖回 ComfyUI 还原（JPEG 的 EXIF 工作流 ComfyUI 前端不一定识别，可用节点的 metadata 输出查看）。

## 文件格式

```
0   6   magic "ENCPNG"
6   1   版本 = 1
7   1   KDF = 1 (PBKDF2-HMAC-SHA256)
8   4   迭代次数 (big-endian, 默认 200000)
12  16  salt
28  12  nonce
40  ..  ciphertext || 16 字节 GCM tag
```
密文内是原样的 PNG / JPEG / WebP / MP4 / MKV / WebM / MOV 字节，格式由文件头识别；旧版 `.png.enc` 文件完全兼容。
单个文件整体加密在内存中完成，单文件上限约 2 GB。
32 字节密钥由 PBKDF2 派生；每个文件随机 salt + nonce；40 字节头部作为 AAD 参与认证，任何篡改或密码错误都会解密失败。

## 说明

- 预览接口 `POST /encrypted_png/preview` 只读取 ComfyUI 的 input/output/temp 目录，拒绝路径穿越。若 ComfyUI 监听在公网（`--listen`），任何能访问它的人都能尝试密码，请自行加访问控制。
- 视频解密在内存中进行，明文只在开启预览时写入 ComfyUI 的 `temp/`（重启清空）。
- 忘记密码无法恢复。

## License
MIT
