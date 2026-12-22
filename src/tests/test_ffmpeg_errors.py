import shutil
import unittest

from shorts.ffmpeg import ERROR_LINES, FFmpeg, FFmpegError, failure_message


class FailureMessageTest(unittest.TestCase):
    def test_only_the_last_lines_and_no_command(self):
        stderr = "\n".join(f"línea {n}" for n in range(300)) + "\nNo space left on device\n\n"
        text = failure_message(["C:/ffmpeg/bin/ffmpeg.exe", "-i", "vídeo muy largo.mkv"], stderr)
        self.assertTrue(text.startswith("ffmpeg falló:"))
        self.assertTrue(text.endswith("No space left on device"))
        self.assertNotIn("vídeo muy largo", text)
        self.assertEqual(len(text.splitlines()), ERROR_LINES + 1)

    def test_silent_failure_says_so(self):
        self.assertEqual(failure_message(["ffprobe"], "  \n"), "ffprobe falló sin decir por qué")

    @unittest.skipUnless(shutil.which("ffmpeg"), "sin ffmpeg")
    def test_a_real_failure_is_short(self):
        with self.assertRaises(FFmpegError) as caught:
            FFmpeg()._run(["ffmpeg", "-hide_banner", "-i", "no_existe_ñ.mkv", "-f", "null", "-"])
        self.assertIn("no_existe_ñ.mkv", str(caught.exception))     # el porqué sí: el archivo no está
        self.assertLessEqual(len(str(caught.exception).splitlines()), ERROR_LINES + 1)


if __name__ == "__main__":
    unittest.main()
