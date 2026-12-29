#!/bin/bash
# Renders the homepage hero animation and writes the videos and stills the page uses to img/home-hero/.
#
#   blender/render.sh                  everything, about 45 minutes on a 4 GB RTX 3050 Ti
#   FRAMES=/some/dir blender/render.sh keeps the frames there; a second run only renders the missing ones
#   LAYOUTS=mobile blender/render.sh   just one of the two layouts
#
# Needs Blender 5.2 or later, an NVIDIA GPU, and ffmpeg with libsvtav1, libx264, libaom and libwebp.
set -euf
cd "$(dirname "$0")"
out=../img/home-hero/upload
frames=${FRAMES:-$(mktemp -d)}
yuv='scale=in_range=pc:out_range=tv:out_color_matrix=bt709:flags=lanczos+accurate_rnd+full_chroma_int'
tags='-color_range tv -colorspace bt709 -color_primaries bt709 -color_trc iec61966-2-1'   # sRGB, so it matches the page in Safari too

for layout in ${LAYOUTS:-desktop mobile}; do
  dir=$frames/$layout
  [ $layout = desktop ] && set -- 1440 35 24 || set -- 1080 40 26   # width, then quality: phone pixels are tiny, so compress harder
  blender -b --factory-startup -P build.py -- --layout $layout --width $1 --spp 32 --range 1:432 --out "$dir" | grep -E '^FRAME|Error' || true

  ffmpeg -v error -y -framerate 30 -i "$dir/%04d.png" -vf $yuv,format=yuv420p10le -c:v libsvtav1 -preset 3 -crf $2 -g 432 \
    -svtav1-params tune=0:enable-overlays=1:color-primaries=1:transfer-characteristics=13:matrix-coefficients=1:color-range=0 \
    $tags -movflags +faststart -an $out-$layout.av1.mp4 &
  ffmpeg -v error -y -framerate 30 -i "$dir/%04d.png" -vf $yuv,format=yuv420p -c:v libx264 -preset veryslow -crf $3 -profile:v high -level 4.0 -refs 4 \
    -x264-params aq-mode=3:aq-strength=0.9:keyint=432 $tags -movflags +faststart -an $out-$layout.mp4 &
  wait

  # First frame while the video loads; the finished dragon mat for visitors who ask for reduced motion
  for still in start:0001 done:0200; do
    ffmpeg -v error -y -i "$dir/${still#*:}.png" -vf scale=out_color_matrix=bt601:out_range=pc,format=yuv420p10le \
      -c:v libaom-av1 -still-picture 1 -crf 22 -cpu-used 3 -f avif $out-${still%:*}-$layout.avif
  done
  if [ $layout = desktop ]; then   # for the few browsers without AVIF
    ffmpeg -v error -y -i "$dir/0001.png" -c:v libwebp -quality 84 $out-start-desktop.webp
  fi
done
ls -la ../img/home-hero | grep upload-
