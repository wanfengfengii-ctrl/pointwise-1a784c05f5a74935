"""Runtime ``verify`` entrypoint: original regression plus blank-beat checks.

Each stage runs in order and the first failure wins, so the process exits
non-zero if any check fails.
"""
import check_project
import blank_verify


def main():
    original = check_project.main()
    if original != 0:
        return original
    return blank_verify.main()


if __name__ == '__main__':
    raise SystemExit(main())
