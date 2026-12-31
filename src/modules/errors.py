"""Errors that end an UltraSinger run: main() prints the message and exits
with the exit code (the GUI reads both, see gui/ultrasinger_runner.py)."""


class UltraSingerError(Exception):
    """An error that ends the run. ``message`` is the console text (it
    already has its ULTRASINGER_HEAD and colours), ``exit_code`` the exit code
    of the process."""

    exit_code = 1

    def __init__(self, message: str = "", exit_code: int | None = None):
        super().__init__(message)
        self.message = message
        if exit_code is not None:
            self.exit_code = exit_code


class UsageError(UltraSingerError):
    """An option of the command line that cannot be used."""


class InputError(UltraSingerError):
    """An input (song file, lyrics file, UltraStar txt) that cannot be used."""


class MissingToolError(UltraSingerError):
    """A program the run needs is not there (FFmpeg)."""


class NoNotesError(UltraSingerError):
    """The run found no notes to write."""


# Exit codes of a RemotePcError that is not about the song. The GUI reads them: it
# waits for the PC, asks, or converts the song on this computer
PC_UNREACHABLE = 101  # no connection
PC_BUSY = 102  # its GPU is in use
PC_NOT_SET_UP = 103  # something has to be set up first (login, host key, UltraSinger there, its version)
PC_LOST = 104  # the connection ended in the middle of a song


class RemotePcError(UltraSingerError):
    """The PC of --remote_host cannot convert, or did not finish. ``short`` is
    why, in a few words without colours (for the line of the GUI)."""

    def __init__(self, message: str = "", exit_code: int | None = None, short: str = ""):
        super().__init__(message, exit_code)
        self.short = short


class EarlyExit(UltraSingerError):
    """The run ends before it starts, without an error (``-h``)."""

    exit_code = 0
