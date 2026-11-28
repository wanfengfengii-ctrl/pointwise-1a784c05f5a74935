"""Runtime ``demo`` entrypoint: original rehearsal demo plus blank-beat demo."""
import blank_demo
import demo


def main():
    demo.main()
    blank_demo.main()


if __name__ == '__main__':
    main()
