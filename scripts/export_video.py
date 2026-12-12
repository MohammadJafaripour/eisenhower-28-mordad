"""Assemble the finished documentary and export its three delivery sizes."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
PRODUCTION = ROOT / 'production'
PRESETS = {720: 18, 480: 21, 360: 23}


def asset(relative_path):
    file = (PRODUCTION / relative_path).resolve()
    if not file.is_relative_to(PRODUCTION) or not file.is_file():
        raise ValueError(f'Timeline asset not found: {relative_path}')
    return file


def load_timeline():
    timeline = json.loads((PRODUCTION / 'timeline.json').read_text(encoding='utf-8'))
    if (timeline['width'], timeline['height'], timeline['fps']) != (720, 720, 24):
        raise ValueError('The timeline must be square 720p at 24 frames per second.')
    shots = timeline['shots']
    if not shots or any(shot['frames'] <= 0 for shot in shots):
        raise ValueError('The timeline contains an empty shot.')
    if sum(shot['frames'] for shot in shots) != timeline['duration_frames']:
        raise ValueError('The timeline duration differs from the sum of its shots.')
    return timeline, [asset(shot['file']) for shot in shots], asset(timeline['audio'])


def run(ffmpeg, *arguments):
    subprocess.run([ffmpeg, '-hide_banner', '-v', 'error', '-xerror', '-y', *map(str, arguments)], check=True)


def quoted_path(path):
    return "'" + path.as_posix().replace("'", "'\\''") + "'"


def assemble(ffmpeg, target, scratch, timeline, shots, audio):
    playlist = scratch / 'cuts.ffconcat'
    playlist.write_text('ffconcat version 1.0\n' + ''.join(f'file {quoted_path(shot)}\n' for shot in shots),
                        encoding='utf-8')
    seconds = timeline['duration_frames'] / timeline['fps']
    run(ffmpeg, '-f', 'concat', '-safe', '0', '-i', playlist, '-i', audio, '-map', '0:v:0', '-map', '1:a:0',
        '-t', seconds, '-c:v', 'libx264', '-preset', 'fast', '-crf', PRESETS[720], '-pix_fmt', 'yuv420p',
        '-c:a', 'copy', '-movflags', '+faststart', target)


def resize(ffmpeg, master, target, size):
    run(ffmpeg, '-i', master, '-map', '0:v:0', '-map', '0:a:0', '-vf', f'scale={size}:{size}:flags=lanczos',
        '-c:v', 'libx264', '-threads', '4', '-preset', 'fast', '-crf', PRESETS[size], '-pix_fmt', 'yuv420p',
        '-c:a', 'copy', '-movflags', '+faststart', target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg', default=shutil.which('ffmpeg'), help='path to the FFmpeg executable')
    parser.add_argument('--quality', type=int, choices=tuple(PRESETS), help='make only the selected square resolution')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'build', help='directory for the exported MP4 files')
    args = parser.parse_args()
    if not args.ffmpeg:
        parser.error('FFmpeg was not found. Install FFmpeg with libx264 or provide --ffmpeg.')

    try:
        timeline, shots, audio = load_timeline()
        resolutions = [args.quality] if args.quality else (480, 360, 720)
        output = args.output_dir.resolve()
        output.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.eisenhower-export-', dir=output) as temp:
            scratch = Path(temp)
            master = scratch / 'sequence-720.mp4'
            assemble(args.ffmpeg, master, scratch, timeline, shots, audio)
            for size in resolutions:
                staged = master if size == 720 else scratch / f'sequence-{size}.mp4'
                if size != 720:
                    resize(args.ffmpeg, master, staged, size)
                run(args.ffmpeg, '-i', staged, '-f', 'null', '-')
                target = output / f'eisenhower-28-mordad-final-{size}p.mp4'
                staged.replace(target)
                print(target, flush=True)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Export failed: {error}\n')


if __name__ == '__main__':
    main()
