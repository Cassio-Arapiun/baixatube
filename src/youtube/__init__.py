def main() -> None:
    from youtube.splash import Splash

    splash = Splash()
    from youtube.app import main as run  # importação demorada (yt-dlp)

    run(splash)
