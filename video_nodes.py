"""
Encrypted video nodes (AES-256-GCM), built on ComfyUI's native VIDEO type.

  Save Encrypted Video  : VIDEO (or IMAGE frames + optional AUDIO) -> output/<prefix>_00001_.mp4.enc
  Load Encrypted Video  : dropdown of *.mp4.enc/*.webm.enc/*.mkv.enc/*.mov.enc -> VIDEO (+ fps, frame count)

The decrypted video is kept in memory (BytesIO); plaintext only touches disk
as an optional preview in ComfyUI's temp/ directory (cleared on restart).
Use the core "Get Video Components" node to turn the VIDEO into IMAGE frames + AUDIO.
"""

import hashlib
import io
import os
import uuid
from fractions import Fraction

import folder_paths

from comfy_api.input_impl import VideoFromComponents, VideoFromFile
from comfy_api.util import VideoCodec, VideoComponents, VideoContainer

from .encpng_core import (
    DEFAULT_ITERATIONS,
    DEFAULT_PASSWORD,
    VIDEO_FORMATS,
    DecryptError,
    detect_format,
    encrypt_bytes,
    resolve_password,
)
from .nodes import _comfy_args, decrypt_named_file, list_encrypted_files, resolve_enc_path

_CONTAINERS = [c for c in VideoContainer.as_input() if c == "auto" or c in VIDEO_FORMATS]
_CODECS = VideoCodec.as_input()
_PW = ("STRING", {"default": DEFAULT_PASSWORD, "multiline": False,
                  "tooltip": f"Default {DEFAULT_PASSWORD}. Empty = use the ENCPNG_PASSWORD environment variable"})


def _preview(filename, kind="temp"):
    # same shape as ComfyUI's ui.PreviewVideo
    return {"images": [{"filename": filename, "subfolder": "", "type": kind}], "animated": (True,)}


class EncryptedVideoSave:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "password": _PW,
                "filename_prefix": ("STRING", {"default": "encrypted/video/ComfyUI"}),
                "format": (_CONTAINERS, {"default": "auto",
                                         "tooltip": "auto = mp4 (webm for av1, mov for prores)"}),
                "codec": (_CODECS, {"default": "auto", "tooltip": "auto = h264 (av1 for webm)"}),
                "fps": ("FLOAT", {"default": 24.0, "min": 1.0, "max": 120.0, "step": 1.0,
                                  "tooltip": "Only used when frames come from the images input"}),
                "embed_workflow": ("BOOLEAN", {"default": True}),
                "show_preview": ("BOOLEAN", {"default": True,
                                             "tooltip": "Show an unencrypted preview from ComfyUI's temp dir"}),
            },
            "optional": {
                "video": ("VIDEO", {"tooltip": "Connect a VIDEO, or connect images (+ audio) instead"}),
                "images": ("IMAGE",),
                "audio": ("AUDIO",),
            },
            "hidden": {"prompt": "PROMPT", "extra_pnginfo": "EXTRA_PNGINFO"},
        }

    RETURN_TYPES = ("VIDEO",)
    RETURN_NAMES = ("video",)
    FUNCTION = "save"
    OUTPUT_NODE = True
    CATEGORY = "video/encryption"

    def save(self, password, filename_prefix, format="auto", codec="auto", fps=24.0, embed_workflow=True,
             show_preview=True, video=None, images=None, audio=None, prompt=None, extra_pnginfo=None):
        pw = resolve_password(password)
        if video is None:
            if images is None:
                raise ValueError("Connect either a video or images input.")
            video = VideoFromComponents(VideoComponents(images=images, audio=audio, frame_rate=Fraction(fps)))

        fmt = format
        if fmt == "auto":
            fmt = {"av1": "webm", "prores": "mov"}.get(codec, "mp4")
        enc_ext, plain_ext, _mime = VIDEO_FORMATS[fmt]

        width, height = video.get_dimensions()
        full_output_folder, filename, counter, subfolder, _ = folder_paths.get_save_image_path(
            filename_prefix, folder_paths.get_output_directory(), width, height
        )

        metadata = None
        if embed_workflow and not (_comfy_args and getattr(_comfy_args, "disable_metadata", False)):
            metadata = {}
            if extra_pnginfo:
                metadata.update(extra_pnginfo)
            if prompt is not None:
                metadata["prompt"] = prompt
            metadata = metadata or None

        # encode to a plain file in temp/ (gives mp4 faststart for browser preview), then encrypt
        temp_dir = folder_paths.get_temp_directory()
        os.makedirs(temp_dir, exist_ok=True)
        plain_name = f"encvid_preview_{uuid.uuid4().hex[:12]}{plain_ext}"
        plain_path = os.path.join(temp_dir, plain_name)
        video.save_to(plain_path, format=VideoContainer(fmt), codec=VideoCodec(codec), metadata=metadata)
        try:
            with open(plain_path, "rb") as f:
                data = f.read()
            out_file = f"{filename}_{counter:05}_{enc_ext}"
            with open(os.path.join(full_output_folder, out_file), "wb") as f:
                f.write(encrypt_bytes(data, pw, DEFAULT_ITERATIONS))
        finally:
            if not show_preview and os.path.exists(plain_path):
                os.remove(plain_path)

        ui = _preview(plain_name) if show_preview else {"images": []}
        return {"ui": ui, "result": (video,)}


class EncryptedVideoLoad:
    @classmethod
    def INPUT_TYPES(cls):
        files = list_encrypted_files("video")
        return {
            "required": {
                "file": (files if files else ["(no encrypted videos found)"],),
                "password": _PW,
                "show_preview": ("BOOLEAN", {"default": True,
                                             "tooltip": "Write a decrypted preview to ComfyUI's temp dir and show it"}),
            }
        }

    RETURN_TYPES = ("VIDEO", "FLOAT", "INT")
    RETURN_NAMES = ("video", "fps", "frame_count")
    FUNCTION = "load"
    OUTPUT_NODE = True
    CATEGORY = "video/encryption"

    def load(self, file, password, show_preview=True):
        try:
            data = decrypt_named_file(file, password)
        except DecryptError as e:
            raise RuntimeError(str(e))
        fmt = detect_format(data)
        if fmt not in VIDEO_FORMATS:
            raise RuntimeError(f"Decrypted data is not a supported video (detected: {fmt}).")

        video = VideoFromFile(io.BytesIO(data))
        try:
            fps = float(video.get_frame_rate())
        except Exception:
            fps = 0.0
        try:
            frames = int(video.get_frame_count())
        except Exception:
            frames = 0

        ui = {"images": []}
        if show_preview:
            digest = hashlib.sha1(file.encode("utf-8")).hexdigest()[:12]
            name = f"encvid_decrypted_{digest}{VIDEO_FORMATS[fmt][1]}"
            with open(os.path.join(folder_paths.get_temp_directory(), name), "wb") as f:
                f.write(data)
            ui = _preview(name)
        return {"ui": ui, "result": (video, fps, frames)}

    @classmethod
    def IS_CHANGED(cls, file, password, show_preview=True):
        try:
            p = resolve_enc_path(file)
            st = os.stat(p)
            key = f"{p}|{st.st_mtime_ns}|{st.st_size}|{password}"
        except Exception:
            key = f"{file}|{password}"
        return hashlib.sha256(key.encode("utf-8")).hexdigest()

    @classmethod
    def VALIDATE_INPUTS(cls, file, password, show_preview=True):
        if not folder_paths.exists_annotated_filepath(file):
            return f"Encrypted file not found: {file}"
        return True


NODE_CLASS_MAPPINGS = {
    "EncryptedVideoSave": EncryptedVideoSave,
    "EncryptedVideoLoad": EncryptedVideoLoad,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "EncryptedVideoSave": "Save Encrypted Video (AES-GCM)",
    "EncryptedVideoLoad": "Load Encrypted Video (AES-GCM)",
}
