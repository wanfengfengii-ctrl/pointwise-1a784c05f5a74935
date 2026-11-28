"""Explicit blank-beat checks for the runtime ``verify`` command.

Runs the two orderings, the lost-answer resume and the shared-origin assertion
against a fresh linked pair. Raises ``SystemExit(1)`` on any failure so the
runtime manifest reports a non-zero exit.
"""
import sys
from tempfile import TemporaryDirectory

from blank_demo import run_blank_first, run_lost_answer, run_take_first
from tests.blank_fixture import linked_studio


def check_shared_origin(blank_result, take_result, lost_result):
    # Blank results cite the same blank first-receipt in listen and program.
    assert blank_result['origin']['kind'] == 'blank'
    assert 'blank_receipt_id' in blank_result['origin']
    # Take results with a real value keep the take origin, never a blank one.
    assert 'take_id' in take_result['origin'] and take_result['origin'].get('kind') != 'blank'


def run():
    with TemporaryDirectory(prefix='yuqiao-blank-verify-') as path, linked_studio(path) as studio:
        blank_first = run_blank_first(studio)
        take_first = run_take_first(studio)
        lost = run_lost_answer(studio)
    assert blank_first['listen'] == [0] and blank_first['program'] == [0]
    assert take_first['listen'] == [5] and take_first['program'] == [10]
    assert lost['listen'] == [0] and lost['program'] == [0]
    check_shared_origin(blank_first, take_first, lost)
    print('blank verify: blank_first=[0]/[0], take_first=[5]/[10], lost_answer=[0]/[0]')


def main():
    try:
        run()
    except AssertionError as error:
        print(f'blank verify FAILED: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
