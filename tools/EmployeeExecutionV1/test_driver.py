"""Fixed synthetic children only. No subject, SDK, action, provider or admission exchange."""
from dataclasses import replace
import json
import os
from pathlib import Path
import signal
from tempfile import TemporaryDirectory
from time import monotonic_ns
import unittest
from unittest.mock import patch

from . import child

from .binding import one_trx, read_exact
from .budget import Deadline, Held, Piece, SECOND, Window
from .child import Command, Executable, _child
from .custody import Ledger, Recovery, Witness, check_guard, check_recovery, reconcile

# This exact executable is for these isolated synthetic processes only, never an SDK or runner pin.
PYTHON = Executable(Path('/usr/bin/python3.13'), '889c603f0d17cb54060951bcf4c4f9b8c9ebd9e52b392c70209bbb9755d797d9')
PROBE = """import json, os, sys
sys.stdout.write(json.dumps([os.getcwd(), sorted(os.environ), sys.executable]))
sys.stderr.buffer.write(b'separate\\x00bytes')
sys.exit(7)"""
SLOW = """import signal, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)
print('started', flush=True)
time.sleep(3)"""
OUTPUT = "import sys; sys.stdout.buffer.write(b'x' * 4096)"


class Files(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir='/dev/shm')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_one_native_file_preserves_the_actual_name(self):
        item = self.root / 'original name.trx'
        item.write_bytes(b'opaque')
        self.assertEqual(one_trx(self.root, None), (item.name, b'opaque'))
        with self.assertRaises(Held):
            one_trx(self.root, 'candidate.trx')
        (self.root / 'another.trx').write_bytes(b'opaque')
        with self.assertRaises(Held):
            one_trx(self.root, None)

    def test_linked_empty_and_oversized_inputs_are_rejected(self):
        target = self.root / 'report.trx'
        target.write_bytes(b'')
        with self.assertRaises(Held):
            read_exact(target)
        target.write_bytes(b'123')
        with self.assertRaises(Held):
            read_exact(target, 2)
        link = self.root / 'copy'
        link.symlink_to(target)
        with self.assertRaises(Held):
            read_exact(link)
        link.unlink()
        link.hardlink_to(target)
        with self.assertRaises(Held):
            read_exact(target)

    def test_acquisition_loss_reconciles_before_error_returns_and_cannot_retry(self):
        calls = []

        class RecoveryOnly:
            @staticmethod
            def recover(target, expiry):
                calls.append((target, expiry))

        with self.assertRaises(KeyboardInterrupt):
            with Ledger(self.root) as log, reconcile(log, RecoveryOnly(), 'synthetic', 123):
                log.note('unknown-allocation', 'synthetic')
                raise KeyboardInterrupt()
        self.assertEqual(calls, [('synthetic', 123)])
        self.assertEqual([json.loads(p.read_bytes())['state'] for p in sorted(self.root.glob('*.json'))],
                         ['intent', 'unknown-allocation', 'refused', 'release-unconfirmed'])
        with self.assertRaises(Held):
            Ledger(self.root)

    def test_failed_journal_does_not_skip_recovery(self):
        calls = []

        class RecoveryOnly:
            @staticmethod
            def recover(target, expiry):
                calls.append((target, expiry))

        with self.assertRaises(FileExistsError):
            with Ledger(self.root) as log, reconcile(log, RecoveryOnly(), 'synthetic', 123):
                (self.root / '0001.json').write_bytes(b'preserved')
                raise RuntimeError('aborted')
        self.assertEqual(calls, [('synthetic', 123)])
        self.assertEqual((self.root / '0001.json').read_bytes(), b'preserved')


class SyntheticChildren(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir='/dev/shm')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.errors = []

    def _command(self, source):
        return Command('isolated', ('python3', '-IBS', '-c', source), self.root, PYTHON,
                       (PYTHON.path.parent,), (('LC_ALL', 'C'), ('HOME', str(self.root))),
                       'synthetic-only')

    def _capture(self, *args):
        self.errors.append(args)

    @staticmethod
    def _window(seconds=2):
        now = monotonic_ns()
        return Window(now, now + seconds * SECOND, now + seconds * SECOND + SECOND // 5)

    def test_explicit_executable_and_pristine_child_context(self):
        result = _child(self._command(PROBE), self._window(), self._capture)
        folder, names, executable = json.loads(result.stdout)
        self.assertEqual((folder, names, Path(executable).resolve()),
                         (str(self.root), ['HOME', 'LC_ALL', 'PATH'], PYTHON.path))
        self.assertEqual(result.stderr, b'separate\x00bytes')
        self.assertEqual(result.actual_exit, 7)
        self.assertEqual(result.command.argv[0], 'python3')
        self.assertLess(result.started_ns, result.finished_ns)
        self.assertGreater(result.kernel_start_ticks, 0)
        self.assertEqual(self.errors, [])
        with self.assertRaises(ChildProcessError):
            os.waitpid(result.pid, os.WNOHANG)

    def test_unresponsive_child_terminated_reaped_and_failure_preserved(self):
        now = monotonic_ns()
        window = Window(now, now + SECOND // 2, now + 3 * SECOND // 4)
        with self.assertRaisesRegex(Held, 'deadline'):
            _child(self._command(SLOW), window, self._capture)
        (_, _, stopped, pid, exit_code, out, _), = self.errors
        self.assertGreaterEqual(stopped, window.stop)
        self.assertEqual((exit_code, out), (-signal.SIGKILL, b'started\n'))
        with self.assertRaises(ChildProcessError):
            os.waitpid(pid, os.WNOHANG)

    def test_cancel_during_stream_collection_stops_owned_child(self):
        with patch.object(child, '_read', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                _child(self._command(SLOW), self._window(), self._capture)
        (_, _, _, pid, status, _, _), = self.errors
        self.assertIn(status, (-signal.SIGTERM, -signal.SIGKILL))
        with self.assertRaises(ChildProcessError):
            os.waitpid(pid, os.WNOHANG)

    def test_overflow_stops_capture_and_reaps_process(self):
        with self.assertRaisesRegex(Held, 'stream bound'):
            _child(replace(self._command(OUTPUT), max_stream=512), self._window(), self._capture)
        (_, _, _, pid, status, _, _), = self.errors
        self.assertIsNotNone(status)
        with self.assertRaises(ChildProcessError):
            os.waitpid(pid, os.WNOHANG)

    def test_rejects_drift_ambiguous_path_and_missed_window_before_start(self):
        command = self._command(PROBE)
        for changed in (replace(command, program=replace(PYTHON, sha256='0' * 64)),
                        replace(command, path=command.path * 2),
                        replace(command, env=command.env + (('PATH', '/usr/bin'),)),
                        replace(command, env=command.env + (('PYTHONPATH', str(self.root)),)),
                        replace(command, env=command.env + (('MSBuildSDKsPath', str(self.root)),)),
                        replace(command, path=(self.root, *command.path)),
                        replace(command, argv=('elsewhere/python3', *command.argv[1:]))):
            with self.subTest(changed=changed):
                with self.assertRaises(Held):
                    _child(changed, self._window(), self._capture)
        with self.assertRaises(Held):
            _child(command, Window(1, 2, 3), self._capture)
        self.assertEqual(self.errors, [])


class Admission(unittest.TestCase):
    parts = (Piece(1, 'prepare', 10), Piece(2, 'invocation', 100, 'native', 15),
             Piece(3, 'settle', 6, 'settle'), Piece(4, 'release', 120, 'release'))

    def test_remainder_charged_for_all_pending_actions_including_termination(self):
        budget = sum(p.total for p in self.parts) * SECOND
        with self.assertRaisesRegex(Held, 'remainder'):
            Deadline(self.parts, 1, budget).begin(1, 1, 20 * SECOND)
        timer = Deadline(self.parts, 1, 1 + budget)
        timer.begin(1, 1, 20 * SECOND)
        timer.finish(10 * SECOND)
        with self.assertRaisesRegex(Held, 'remainder'):
            timer.begin(10 * SECOND + 2, 10 * SECOND, 150 * SECOND)

    def test_step_limits_rechecked_even_when_job_fits(self):
        timer = Deadline(self.parts, 1, 1501 * SECOND)
        timer.begin(1, 1, 11 * SECOND)
        timer.finish(2 * SECOND)
        with self.assertRaisesRegex(Held, 'step remainder'):
            timer.begin(3 * SECOND, 2 * SECOND, 118 * SECOND - 1)

    def test_no_success_during_termination_grace(self):
        timer = Deadline(self.parts[1:], 1, 1501 * SECOND)
        timer.begin(1, 1, 140 * SECOND)
        with self.assertRaises(Held):
            timer.finish(100 * SECOND + 2)

    def test_settlement_has_an_actual_five_second_minimum(self):
        timer = Deadline(self.parts[2:], 1, 1501 * SECOND)
        timer.begin(1, 1, 15 * SECOND)
        with self.assertRaises(Held):
            timer.finish(5 * SECOND)
        timer.finish(5 * SECOND + 1)
        with self.assertRaises(Held):
            timer.begin(4 * SECOND, 4 * SECOND, 130 * SECOND)

    def test_recovery_does_not_infer_release_from_partial_or_late_records(self):
        short = Recovery(2, SECOND, 7 * SECOND, 8 * SECOND, 9 * SECOND, b'unverified')
        for item in (None, short, replace(short, settled_ns=6 * SECOND, cleanup_finished_ns=4),
                     replace(short, settled_ns=6 * SECOND, post_cleanup_guard_ns=150 * SECOND)):
            with self.assertRaises(Held):
                check_recovery(item, 1, 160 * SECOND, 155 * SECOND)

    def test_floor_unknown_native_and_stale_observations_fail_closed(self):
        row = Witness('guard', 7, 4194304, 0, 0, b'placeholder\nplaceholder\n', 1)
        for change in (dict(free_kib=4194303), dict(unknown=1), dict(native=1), dict(native=False),
                       dict(observed_ns=0), dict(verified_kernel_rows=0), dict(stage='wrong')):
            with self.assertRaises(Held):
                check_guard(replace(row, **change), 'guard', 5, 9, 'fixture', {})
