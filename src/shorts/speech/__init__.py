"""La voz de un vídeo comentado: transcripción (con marcas de tiempo por palabra) y subtítulos."""
from .exclamations import exclamation_seconds, normalize
from .transcript import Word, load_words, save_words, saved_words, stored_words, transcript_path
from .subtitles import SubtitleStyle, clip_subtitles, phrases

__all__ = ["exclamation_seconds", "normalize", "saved_words", "transcript_path", "Word", "load_words", "save_words", "stored_words", "SubtitleStyle", "clip_subtitles", "phrases"]
