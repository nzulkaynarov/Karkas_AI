"""Frames of a fly-around into one MP4 with Blender's own encoder (the host has no ffmpeg).

blender -b --factory-startup -P frames_to_video.py -- <frames_dir> <out.mp4> [fps]
"""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path

import bpy

args = sys.argv[sys.argv.index("--") + 1 :]
frames = sorted(Path(args[0]).glob("*.png"))
scene = bpy.context.scene
editor = scene.sequence_editor_create()
strips = editor.strips if hasattr(editor, "strips") else editor.sequences
strip = strips.new_image("orbit", str(frames[0]), 1, 1)
for frame in frames[1:]:
    strip.elements.append(frame.name)
image = bpy.data.images.load(str(frames[0]))
scene.render.resolution_x, scene.render.resolution_y = image.size
scene.render.resolution_percentage = 100
scene.render.fps = int(args[2]) if len(args) > 2 else 24
scene.frame_start, scene.frame_end = 1, len(frames)
scene.view_settings.view_transform = "Standard"  # the frames are finished pictures
with contextlib.suppress(AttributeError, TypeError):
    scene.render.image_settings.media_type = "VIDEO"
with contextlib.suppress(TypeError):
    scene.render.image_settings.file_format = "FFMPEG"
scene.render.ffmpeg.format = "MPEG4"
scene.render.ffmpeg.codec = "H264"
scene.render.ffmpeg.constant_rate_factor = "HIGH"
scene.render.filepath = args[1]
scene.render.use_file_extension = False
bpy.ops.render.render(animation=True)
