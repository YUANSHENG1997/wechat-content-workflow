from __future__ import annotations

from pathlib import Path
import argparse
import json

from .commands import (
    run_doctor,
    run_draft,
    run_draft_markdown_videos,
    run_publish,
    run_serve,
    run_status,
)


def main() -> None:
    parser = argparse.ArgumentParser(prog="wechat-copilot")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("doctor", help="verify AppID/AppSecret and IP whitelist by fetching access_token")

    draft_parser = subparsers.add_parser("draft", help="upload a Markdown article to WeChat draft box")
    draft_parser.add_argument("path", type=Path)

    draft_videos_parser = subparsers.add_parser(
        "draft-markdown-videos",
        help="upload local mp4 links as permanent video materials and create a WeChat draft",
    )
    draft_videos_parser.add_argument("path", type=Path)
    draft_videos_parser.add_argument("--cover", type=Path, required=True)

    publish_parser = subparsers.add_parser("publish", help="submit a draft media_id to WeChat publish API")
    publish_parser.add_argument("media_id")

    status_parser = subparsers.add_parser("status", help="query publish status by publish_id")
    status_parser.add_argument("publish_id")

    subparsers.add_parser("serve", help="start callback monitor server")

    args = parser.parse_args()

    if args.command == "serve":
        run_serve()
        return

    if args.command == "draft":
        result = run_draft(args.path)
    elif args.command == "draft-markdown-videos":
        result = run_draft_markdown_videos(args.path, args.cover)
    elif args.command == "doctor":
        result = run_doctor()
    elif args.command == "publish":
        result = run_publish(args.media_id)
    elif args.command == "status":
        result = run_status(args.publish_id)
    else:
        raise RuntimeError(f"Unknown command: {args.command}")

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
