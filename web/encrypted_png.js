import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

// Front-end for "Load Encrypted Image (AES-GCM)" and "Load Encrypted Video (AES-GCM)":
//  - 🔄 button refreshes the file dropdown without restarting ComfyUI
//  - 👁 button (and changing the file) decrypts on the server and previews in-node
//  - the password field is masked on screen

const NODES = { EncryptedPNGLoad: "image", EncryptedVideoLoad: "video" };

function maskPasswordWidget(node) {
    const w = node.widgets?.find((x) => x.name === "password");
    if (!w || w._encpngMasked) return;
    w._encpngMasked = true;
    const orig = w.draw;
    if (typeof orig === "function") {
        w.draw = function (ctx, n, width, y, height) {
            const real = this.value;
            this.value = real ? "•".repeat(Math.min(String(real).length, 16)) : "";
            try {
                return orig.call(this, ctx, n, width, y, height);
            } finally {
                this.value = real;
            }
        };
    }
}

async function refreshList(node) {
    const kind = node._encpngKind || "image";
    const fileW = node.widgets.find((w) => w.name === "file");
    const res = await api.fetchApi(`/encrypted_png/list?kind=${kind}`);
    const { files } = await res.json();
    fileW.options.values = files.length ? files : [kind === "video" ? "(no encrypted videos found)" : "(no encrypted files found)"];
    if (!fileW.options.values.includes(fileW.value)) fileW.value = fileW.options.values[0];
    app.graph.setDirtyCanvas(true, true);
}

async function preview(node, quiet = false) {
    const file = node.widgets.find((w) => w.name === "file")?.value;
    const password = node.widgets.find((w) => w.name === "password")?.value ?? "";
    if (!file || file.startsWith("(no ")) return;
    const res = await api.fetchApi("/encrypted_png/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ file, password }),
    });
    if (!res.ok) {
        let msg = res.statusText;
        try { msg = (await res.json()).error || msg; } catch {}
        if (!quiet) alert(`Encrypted preview: ${msg}`);
        node.imgs = undefined;
        if (node._encpngVideo) node._encpngVideo.style.display = "none";
        app.graph.setDirtyCanvas(true, true);
        return;
    }
    const blob = await res.blob();
    if (node._encpngUrl) URL.revokeObjectURL(node._encpngUrl);
    node._encpngUrl = URL.createObjectURL(blob);
    if (node._encpngKind === "video") {
        showVideo(node, node._encpngUrl);
        return;
    }
    const img = new Image();
    img.onload = () => {
        node.imgs = [img];
        node.imageIndex = 0;
        node.setSizeForImage?.();
        app.graph.setDirtyCanvas(true, true);
    };
    img.src = node._encpngUrl;
}

function ensureVideoWidget(node) {
    if (node._encpngVideo) return node._encpngVideo;
    const video = document.createElement("video");
    Object.assign(video, { controls: true, loop: true, muted: true, playsInline: true });
    Object.assign(video.style, { width: "100%", maxHeight: "100%", objectFit: "contain", display: "none" });
    if (typeof node.addDOMWidget === "function") {
        node.addDOMWidget("encpng_video_preview", "preview", video, { serialize: false, hideOnZoom: false });
    }
    node._encpngVideo = video;
    return video;
}

function showVideo(node, url) {
    const video = ensureVideoWidget(node);
    video.src = url;
    video.style.display = "";
    video.onloadedmetadata = () => {
        const w = Math.max(node.size[0], 300);
        const h = (w * video.videoHeight) / Math.max(video.videoWidth, 1);
        node.setSize([w, Math.max(node.size[1], node.computeSize?.()[1] ?? 0) + Math.min(h, 512)]);
        app.graph.setDirtyCanvas(true, true);
    };
    video.play?.().catch(() => {});
}

app.registerExtension({
    name: "EncryptedPNG.LoadPreview",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        const kind = NODES[nodeData.name];
        if (!kind) return;

        const onCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const r = onCreated?.apply(this, arguments);
            const node = this;
            node._encpngKind = kind;
            maskPasswordWidget(node);

            const fileW = node.widgets.find((w) => w.name === "file");
            const cb = fileW.callback;
            fileW.callback = function () {
                const out = cb?.apply(this, arguments);
                preview(node, true);
                return out;
            };

            node.addWidget("button", "🔄 refresh file list", null, () => refreshList(node));
            node.addWidget("button", "👁 preview (decrypt)", null, () => preview(node));
            return r;
        };

        if (kind === "video") {
            // after a run the server's own preview takes over; hide the pre-run one
            const onExecuted = nodeType.prototype.onExecuted;
            nodeType.prototype.onExecuted = function () {
                if (this._encpngVideo) {
                    this._encpngVideo.pause?.();
                    this._encpngVideo.style.display = "none";
                }
                return onExecuted?.apply(this, arguments);
            };
        }

        const onRemoved = nodeType.prototype.onRemoved;
        nodeType.prototype.onRemoved = function () {
            if (this._encpngUrl) URL.revokeObjectURL(this._encpngUrl);
            return onRemoved?.apply(this, arguments);
        };
    },
});
