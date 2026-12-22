"""Tests for the lyrics in Latin letters and their second chart."""

import os
import tempfile
import unittest

from korean_romanizer.romanizer import Romanizer

from modules import romanization
from modules.romanization import ROMANIZED_SUFFIX, romanize_notes, romanized_chart, write_romanized_chart


def _one(text: str, language: str | None = None) -> str:
    return romanize_notes([text], language)[0]


class TestCyrillic(unittest.TestCase):
    def test_letters_of_the_community_spelling(self):
        self.assertEqual(_one("Тихий"), "Tikhiy")
        self.assertEqual(_one("синий цвет"), "siniy tsvet")
        self.assertEqual(_one("жизнь"), "zhizn'")
        self.assertEqual(_one("чашка шёпот"), "chashka shyopot")
        self.assertEqual(_one("ты"), "ty")
        self.assertEqual(_one("щука юла яма"), "schuka yula yama")
        self.assertEqual(_one("объезд"), "obyezd")

    def test_e_is_ye_after_a_vowel_a_sign_or_at_the_start(self):
        self.assertEqual(_one("мое"), "moye")
        self.assertEqual(_one("ее"), "yeye")
        self.assertEqual(_one("пьет"), "p'yet")
        self.assertEqual(_one("мне"), "mne")
        self.assertEqual(_one("нет"), "net")

    def test_the_letter_before_decides_across_the_end_of_a_note(self):
        self.assertEqual(romanize_notes(["мо", "е", " се", "рд", "це"]), ["mo", "ye", " se", "rd", "tse"])

    def test_capitals(self):
        self.assertEqual(_one("Жизнь Щи"), "Zhizn' Schi")
        self.assertEqual(_one("ЖИЗНЬ"), "ZHIZN'")
        self.assertEqual(_one("ЩЕ"), "SCHE")
        self.assertEqual(_one("Ее"), "Yeye")

    def test_a_word_of_capitals_stays_capitals_to_its_last_letter(self):
        self.assertEqual(romanize_notes(["ЛЮБЛЮ", " МЕЧ"]), ["LYUBLYU", " MECH"])
        self.assertEqual(_one("ЖУЖ"), "ZHUZH")
        self.assertEqual(_one("ЩЩ"), "SCHSCH")
        self.assertEqual(_one("ЕЛЕХ."), "YELEKH.")
        self.assertEqual(_one("Я"), "Ya")
        self.assertEqual(_one("Мечта Ж"), "Mechta Zh")

    def test_a_note_of_a_letter_without_a_sound_keeps_a_text(self):
        self.assertEqual(romanize_notes(["об", "ъ", "ем"]), ["ob", "~", "yem"])

    def test_a_letter_with_an_accent_of_its_own(self):
        self.assertEqual(_one("и\u0306"), "y")  # й, decomposed
        self.assertEqual(_one("за\u0301мок"), "zamok")  # a stress mark

    def test_a_letter_that_changes_length_in_small_letters_shifts_nothing(self):
        self.assertEqual(romanize_notes(["\u0130 ", "Привет"]), ["\u0130 ", "Privet"])

    def test_letters_that_depend_on_the_language(self):
        self.assertEqual(_one("гарно", "uk"), "harno")
        self.assertEqual(_one("гарно", "ru"), "garno")
        self.assertEqual(_one("ти", "uk"), "ty")
        self.assertEqual(_one("България", "bg"), "Balgariya")
        self.assertEqual(_one("Київ", "uk"), "Kyyiv")
        self.assertEqual(_one("България", "Bulgarian"), "Balgariya")
        self.assertEqual(_one("гарно", "uk-UA"), "harno")
        self.assertEqual(_one("гарно", "nonsense"), "garno")

    def test_serbian_letters(self):
        self.assertEqual(_one("љубав њега ђак"), "ljubav njega djak")

    def test_other_characters_stay(self):
        self.assertEqual(_one("да, нет! ~ 2x"), "da, net! ~ 2x")


class TestGreek(unittest.TestCase):
    def test_letters_without_accents(self):
        self.assertEqual(_one("Ελλάδα"), "Ellada")
        self.assertEqual(_one("αγάπη"), "agapi")
        self.assertEqual(_one("θάλασσα ψυχή"), "thalassa psychi")
        self.assertEqual(_one("ΩΡΑ"), "ORA")
        self.assertEqual(_one("ΕΛΕΧ"), "ELECH")
        self.assertEqual(_one("ά"), "a")

    def test_pairs_read_as_one_sound(self):
        self.assertEqual(_one("και"), "ke")
        self.assertEqual(_one("Ουρανός"), "Ouranos")
        self.assertEqual(_one("αγγελος"), "angelos")
        self.assertEqual(_one("μπαμπά"), "bamba")
        self.assertEqual(_one("ντομάτα"), "domata")
        self.assertEqual(_one("πόντος"), "pondos")

    def test_marks_that_keep_two_vowels_apart(self):
        self.assertEqual(_one("τσάι"), "tsai")
        self.assertEqual(_one("πλάι"), "plai")
        self.assertEqual(_one("ρολόι"), "roloi")
        self.assertEqual(_one("ΐ"), "i")
        self.assertEqual(_one("καί"), "ke")
        self.assertEqual(_one("ούτε"), "oute")

    def test_au_and_eu_follow_the_next_sound(self):
        self.assertEqual(_one("αυτό"), "afto")
        self.assertEqual(_one("ευχαριστώ"), "efcharisto")
        self.assertEqual(_one("αύριο"), "avrio")
        self.assertEqual(_one("ευρώ"), "evro")

    def test_accent_as_a_character_of_its_own(self):
        self.assertEqual(_one("ά"), "a")

    def test_a_pair_across_the_end_of_a_note(self):
        self.assertEqual(romanize_notes(["κα", "ι"]), ["ka", "i"])
        self.assertEqual(romanize_notes(["κ", "αι"]), ["k", "e"])


class TestChinese(unittest.TestCase):
    def test_pinyin_with_tone_marks(self):
        self.assertEqual(_one("你"), "nǐ")
        self.assertEqual(romanize_notes(["你", "好", "吗"]), ["nǐ", "hǎo", "ma"])
        self.assertEqual(_one("女"), "nǚ")

    def test_a_character_is_read_by_its_word_across_the_end_of_a_note(self):
        self.assertEqual(romanize_notes(["银", "行"]), ["yín", "háng"])
        self.assertEqual(romanize_notes(["行", "走"]), ["xíng", "zǒu"])

    def test_characters_of_one_note_are_apart(self):
        self.assertEqual(_one("你好"), "nǐ hǎo")
        self.assertEqual(romanize_notes(["你好", "吗"]), ["nǐ hǎo", "ma"])

    def test_text_around_stays(self):
        self.assertEqual(romanize_notes(["Oh ", "你", "，", "~"]), ["Oh ", "nǐ", "，", "~"])

    def test_han_of_a_song_in_japanese_or_korean_is_not_pinyin(self):
        self.assertEqual(_one("愛", "ja"), "ai")
        self.assertEqual(_one("愛", "Japanese"), "ai")
        self.assertEqual(_one("愛", "ja-JP"), "ai")
        self.assertEqual(_one("愛", "ko"), "愛")
        self.assertEqual(romanize_notes(["私", "は"]), ["watashi", "wa"])  # kana: Japanese, whatever the language
        self.assertEqual(_one("愛", "zh"), "ài")


class TestJapanese(unittest.TestCase):
    def test_kana_by_the_syllable(self):
        self.assertEqual(romanize_notes(["あ", "り", "が", "と", "う"], "ja"), ["a", "ri", "ga", "to", "u"])
        self.assertEqual(romanize_notes(["し", "ち", "つ", "ふ"], "ja"), ["shi", "chi", "tsu", "fu"])
        self.assertEqual(romanize_notes(["ラ", "ー", "メ", "ン"], "ja"), ["ra", "a", "me", "n"])

    def test_small_kana_with_the_kana_before(self):
        self.assertEqual(romanize_notes(["きゃ", "しゅ"], "ja"), ["kya", "shu"])
        self.assertEqual(romanize_notes(["き", "ゃ"], "ja"), ["ky", "a"])
        self.assertEqual(romanize_notes(["ティ"], "ja"), ["ti"])

    def test_a_double_consonant_is_the_first_letter_of_the_next_sound(self):
        self.assertEqual(romanize_notes(["きって"], "ja"), ["kitte"])
        self.assertEqual(romanize_notes(["き", "っ", "て"], "ja"), ["ki", "t", "te"])
        self.assertEqual(romanize_notes(["ま", "っ", "ち"], "ja"), ["ma", "c", "chi"])

    def test_kanji_with_their_okurigana(self):
        self.assertEqual(romanize_notes(["食", "べ", "る"], "ja"), ["ta", "be", "ru"])
        self.assertEqual(romanize_notes(["食べる"], "ja"), ["taberu"])

    def test_a_kanji_word_is_shared_out_over_its_notes(self):
        self.assertEqual(romanize_notes(["東", "京"], "ja"), ["tou", "kyou"])
        self.assertEqual(romanize_notes(["東京"], "ja"), ["toukyou"])
        self.assertEqual(romanize_notes(["時", "々"], "ja"), ["toki", "doki"])

    def test_every_note_of_a_kanji_word_gets_a_syllable(self):
        self.assertEqual(romanize_notes(["日", "本", "語"], "ja"), ["ni", "hon", "go"])
        self.assertNotIn("~", romanize_notes(["二", "十", "歳"], "ja"))
        self.assertNotIn("~", romanize_notes(["大", "丈", "夫"], "ja"))

    def test_a_character_outside_the_bmp_does_not_stop_the_run(self):
        self.assertEqual(romanize_notes(["愛", "愛", "𠮷"], "ja")[2], "𠮷")
        self.assertEqual(romanize_notes(["あ", "𠮷", "い"], "ja")[0], "a")

    def test_loan_sounds(self):
        self.assertEqual(romanize_notes(["シェ", "ジェ", "チェ"], "ja"), ["she", "je", "che"])

    def test_the_particles(self):
        self.assertEqual(romanize_notes(["私", "は", "君", "を"], "ja")[1::2], ["wa", "wo"])
        self.assertEqual(romanize_notes(["今", "日", "は"], "ja"), ["kyo", "u", "wa"])
        self.assertEqual(romanize_notes(["東京", "へ", "行", "く"], "ja")[1], "e")
        self.assertEqual(romanize_notes(["は", "な"], "ja"), ["ha", "na"])  # not a particle: the start of a word

    def test_a_song_with_kana_is_japanese_whatever_the_language(self):
        self.assertEqual(romanize_notes(["私", "が", "て"]), ["watashi", "ga", "te"])

    def test_characters_the_reading_cannot_be_shared_to_get_no_letters_of_another_note(self):
        self.assertEqual("".join(romanize_notes(["日", "本"], "ja")), "nippon")

    def test_latin_letters_and_punctuation_stay(self):
        self.assertEqual(romanize_notes(["Oh ", "あ", "、", "~"], "ja"), ["Oh ", "a", "、", "~"])

    def test_a_chart_of_a_japanese_song(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        chart = os.path.join(folder.name, "song.txt")
        with open(chart, "w", encoding="utf-8") as file:
            file.write("#TITLE:愛\n: 0 4 5 私\n: 4 4 5 し\n: 8 4 5 て\nE\n")
        with open(romanized_chart(chart, "ja"), encoding="utf-8") as file:
            self.assertEqual(file.read().split("\n")[1:4], [": 0 4 5 watashi", ": 4 4 5 shi", ": 8 4 5 te"])


# Lyric lines (one character to a note) and their romaji, written by hand to score the readings of
# pykakasi: the library's Japanese charts are romaji already, with no kanji to read
JAPANESE_LINES = [
    ("私は君を愛してる", "watashi wa kimi wo ai shi te ru"),
    ("夢を見ている", "yume wo mi te i ru"),
    ("桜が咲く", "sakura ga saku"),
    ("空を飛びたい", "sora wo tobi ta i"),
    ("光の中へ", "hikari no naka e"),
    ("明日はきっと晴れる", "ashita wa kitto hareru"),
    ("心の奥で", "kokoro no oku de"),
    ("世界中に", "sekaijuu ni"),
    ("永遠に続く", "eien ni tsuzuku"),
    ("あなたに会いたい", "anata ni aitai"),
    ("涙が止まらない", "namida ga tomaranai"),
    ("海の向こう", "umi no mukou"),
    ("風が吹いている", "kaze ga fuite iru"),
    ("星空の下", "hoshizora no shita"),
    ("今日も一人", "kyou mo hitori"),
    ("言葉にできない", "kotoba ni dekinai"),
    ("手を伸ばして", "te wo nobashite"),
    ("未来へ", "mirai e"),
    ("愛している", "ai shite iru"),
    ("大好きだよ", "daisuki da yo"),
    ("ありがとう", "arigatou"),
    ("さよなら", "sayonara"),
    ("ラーメン食べたい", "raamen tabetai"),
    ("東京の夜", "toukyou no yoru"),
    ("友達", "tomodachi"),
    ("笑顔", "egao"),
    ("恋をした", "koi wo shita"),
    ("時間", "jikan"),
    ("約束", "yakusoku"),
    ("悲しみ", "kanashimi"),
    ("歌って", "utatte"),
    ("走る", "hashiru"),
    ("強く", "tsuyoku"),
    ("優しい", "yasashii"),
    ("一緒に", "issho ni"),
    ("君がいない", "kimi ga inai"),
    ("僕たちの", "bokutachi no"),
    ("夏の日", "natsu no hi"),
    ("雨の中", "ame no naka"),
    ("白い雪", "shiroi yuki"),
    ("今日は晴れ", "kyou wa hare"),
    ("夜明けの空", "yoake no sora"),
    ("君の声が聞こえる", "kimi no koe ga kikoeru"),
    ("僕は歩いていく", "boku wa aruite iku"),
    ("風の中で", "kaze no naka de"),
    ("愛を歌おう", "ai wo utaou"),
    ("泣かないで", "nakanaide"),
    ("忘れないよ", "wasurenai yo"),
    ("青い空", "aoi sora"),
    ("夢の続き", "yume no tsuzuki"),
    ("星に願いを", "hoshi ni negai wo"),
    ("二人で歩こう", "futari de arukou"),
    ("春が来た", "haru ga kita"),
    ("秋の夜長", "aki no yonaga"),
    ("冬の朝", "fuyu no asa"),
    ("花びらが舞う", "hanabira ga mau"),
    ("月明かりの下", "tsukiakari no shita"),
    ("大切な人", "taisetsu na hito"),
    ("守りたいもの", "mamoritai mono"),
    ("信じている", "shinjite iru"),
    ("明日へ向かって", "ashita e mukatte"),
    ("昨日の夢", "kinou no yume"),
    ("今を生きる", "ima wo ikiru"),
    ("私の声", "watashi no koe"),
    ("貴方に届け", "anata ni todoke"),
    ("笑ってよ", "waratte yo"),
    ("手をつないで", "te wo tsunaide"),
    ("抱きしめて", "dakishimete"),
    ("輝く未来", "kagayaku mirai"),
    ("遠い街", "tooi machi"),
    ("川の流れ", "kawa no nagare"),
    ("山の向こう", "yama no mukou"),
    ("夕焼け空", "yuuyakezora"),
    ("雨上がり", "ameagari"),
    ("虹の彼方", "niji no kanata"),
    ("孤独な夜", "kodoku na yoru"),
    ("痛みを抱いて", "itami wo daite"),
    ("眠れない夜", "nemurenai yoru"),
    ("恋の歌", "koi no uta"),
    ("好きだと言って", "suki da to itte"),
    ("会いに行く", "ai ni iku"),
    ("約束の場所", "yakusoku no basho"),
    ("変わらない想い", "kawaranai omoi"),
    ("何度でも", "nando demo"),
    ("最後の夜", "saigo no yoru"),
    ("始まりの朝", "hajimari no asa"),
    ("旅立ちの日", "tabidachi no hi"),
    ("自由な心", "jiyuu na kokoro"),
    ("強くなりたい", "tsuyoku naritai"),
    ("一人じゃない", "hitori janai"),
    ("友よ", "tomo yo"),
    ("故郷の歌", "furusato no uta"),
    ("本当の気持ち", "hontou no kimochi"),
    ("素直になれない", "sunao ni narenai"),
    ("彼女の笑顔", "kanojo no egao"),
    ("彼は走る", "kare wa hashiru"),
    ("教室の窓", "kyoushitsu no mado"),
    ("放課後の空", "houkago no sora"),
    ("電車に乗って", "densha ni notte"),
    ("桜の下で", "sakura no shita de"),
]


class TestJapaneseReadings(unittest.TestCase):
    def test_most_of_a_hand_made_sample_of_lines_is_read_right(self):
        wrong = [text for text, romaji in JAPANESE_LINES
                 if "".join(romanize_notes(list(text), "ja")) != romaji.replace(" ", "")]
        # the misses are words pykakasi reads in one way, outside the table of lyric readings:
        # 月明かりの下 ("getsumeikari" for "tsukiakari") and 夕焼け空 ("yuuyakesora" for "yuuyakezora")
        self.assertEqual(wrong, ["月明かりの下", "夕焼け空"])

    def test_a_word_is_read_as_a_song_sings_it(self):
        for text, romaji in (("明日", "ashita"), ("私", "watashi"), ("君", "kimi"), ("夏の日", "natsunohi"),
                             ("大切な人", "taisetsunahito"), ("今日は晴れ", "kyouwahare")):
            with self.subTest(text=text):
                self.assertEqual("".join(romanize_notes(list(text), "ja")), romaji)


class TestParticlesJoinedToKana(unittest.TestCase):
    """pykakasi reads 明日は|きっと as 明日 + はきっと: the は of the particle is set apart."""

    def test_a_particle_after_a_kanji_word_joined_to_the_kana_after_it(self):
        self.assertEqual("".join(romanize_notes(list("明日はきっと"), "ja")), "ashitawakitto")
        self.assertEqual("".join(romanize_notes(list("海へいこう"), "ja")), "umieikou")

    def test_the_words_are_split_only_after_a_kanji(self):
        words = [{"orig": "明日", "hira": "あした"}, {"orig": "はきっと", "hira": "はきっと"}]
        self.assertEqual([w["orig"] for w in romanization._particles_apart(words)], ["明日", "は", "きっと"])
        words = [{"orig": "あ", "hira": "あ"}, {"orig": "はきっと", "hira": "はきっと"}]
        self.assertEqual(romanization._particles_apart(words), words)


class TestOtherScripts(unittest.TestCase):
    def test_thai_a_note_at_a_time(self):
        self.assertEqual(romanize_notes(["สวัส", "ดี"], "th"), ["swat", "dii"])

    def test_arabic_and_hebrew_come_without_vowels(self):
        self.assertEqual(romanize_notes(["مر", "حبا"]), ["mr", "hba"])
        self.assertEqual(romanize_notes(["של", "ום"]), ["shl", "vm"])

    def test_indic_and_other_scripts(self):
        self.assertEqual(romanize_notes(["न", "म", "स्ते"], "hi"), ["na", "ma", "ste"])
        self.assertEqual(romanize_notes(["ሰ", "ላ", "ም"]), ["sa", "laa", "me"])
        self.assertEqual(romanize_notes(["გა", "მარ"]), ["ga", "mar"])

    def test_marks_stay_with_their_letter_and_notes_apart(self):
        notes = romanize_notes(["ครับ", "ครับ"], "th")
        self.assertEqual(notes, ["khrap", "khrap"])

    def test_fullwidth_and_halfwidth_letters_are_romanized_too(self):
        self.assertEqual(romanize_notes(["ＡＢ"]), ["AB"])
        self.assertEqual(romanize_notes(["ｱｲ"]), ["ai"])

    def test_joiners_stay_in_the_word_and_out_of_the_letters(self):
        self.assertNotIn("\u200c", romanize_notes(["می\u200cخواهم"], "fa")[0])
        self.assertNotIn("\u200d", romanize_notes(["क\u200d\u094dष"], "hi")[0])

    def test_other_text_stays(self):
        self.assertEqual(romanize_notes(["Hello ", "สวัสดี", "!", "é"]), ["Hello ", "swatdii", "!", "é"])

    def test_the_scripts_with_a_romanization_of_their_own_are_not_uroman(self):
        self.assertEqual(romanize_notes(["Привет"]), ["Privet"])
        self.assertEqual(romanize_notes(["ラー", "愛"], "ja"), ["raa", "ai"])
        self.assertEqual(romanize_notes(["ΑΒ"]), ["AV"])

    def test_a_chart_of_a_thai_song(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        chart = os.path.join(folder.name, "song.txt")
        with open(chart, "w", encoding="utf-8") as file:
            file.write("#TITLE:x\n: 0 4 5 สวัส\n: 4 4 5 ดี\nE\n")
        with open(romanized_chart(chart, "th"), encoding="utf-8") as file:
            self.assertEqual(file.read().split("\n")[1:3], [": 0 4 5 swat", ": 4 4 5 dii"])


class TestKorean(unittest.TestCase):
    def test_revised_romanization(self):
        self.assertEqual(_one("사랑해"), "saranghae")
        self.assertEqual(_one("좋아"), "joa")

    def test_a_syllable_for_each_note(self):
        self.assertEqual(romanize_notes(["사", "랑", "해"]), ["sa", "rang", "hae"])
        self.assertEqual(romanize_notes(["국", "물"]), ["guk", "mul"])

    def test_the_words_are_romanized_as_a_whole(self):
        pieces = romanize_notes(["값", "이"])
        self.assertEqual("".join(pieces), "gapsi")
        self.assertEqual(len(pieces), 2)

    def test_a_syllable_that_rewrites_the_one_before_keeps_the_word_whole(self):
        for word in ("있어요", "닭을", "꽃이", "한국어", "읽어요", "없었어", "밥을", "옷이", "낳다", "놓고"):
            pieces = romanize_notes(list(word))
            self.assertEqual("".join(pieces), Romanizer(word).romanize(), word)
            self.assertEqual(len(pieces), len(word))

    def test_a_note_that_loses_all_its_letters_keeps_a_text(self):
        self.assertTrue(all(romanize_notes(list("있어요"))))

    def test_a_sequence_the_library_fails_on_is_romanized_syllable_by_syllable(self):
        for word in ("않라", "많마", "끊바", "괜찮파"):
            pieces = romanize_notes(list(word))
            self.assertEqual(len(pieces), len(word))
            self.assertTrue(all(pieces), word)
            self.assertEqual(_one(word, "ko"), "".join(pieces))

    def test_words_are_apart_and_other_text_stays(self):
        self.assertEqual(romanize_notes(["사랑", " 해", "~", "!"]), ["sarang", " hae", "~", "!"])
        self.assertEqual(_one("Oh 사랑"), "Oh sarang")


class TestLatin(unittest.TestCase):
    def test_latin_text_stays(self):
        texts = ["Hel", "lo ", "wörld", "~", "ça", "va?"]
        self.assertEqual(romanize_notes(texts), texts)

    def test_mixed_text_changes_only_the_other_script(self):
        self.assertEqual(_one("Love моя"), "Love moya")

    def test_every_note_keeps_a_text(self):
        texts = ["Мо", "~", " ", "е"]
        self.assertEqual(len(romanize_notes(texts)), len(texts))


CHART = (
    "#VERSION:1.0.0\n#TITLE:Тихий дом\n#ARTIST:Иван\n#LANGUAGE:Russian\n#BPM:120\n#GAP:500\n"
    ": 0 4 5 Ти\n: 4 4 7 хий\n* 8 2 9  дом\n- 12\nF 14 2 0  ~\nR 16 2 0  Ее\nE\n"
)


class TestRomanizedChart(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.chart = os.path.join(self.folder.name, "Иван - Тихий дом.txt")

    def _write(self, text: str, newline: str = "\n") -> None:
        with open(self.chart, "w", encoding="utf-8", newline="") as file:
            file.write(text.replace("\n", newline))

    def _read(self, path: str) -> list[str]:
        with open(path, encoding="utf-8", newline="") as file:
            return file.read().split("\n")

    def test_the_twin_has_the_notes_of_the_chart_with_latin_lyrics(self):
        self._write(CHART)
        twin = romanized_chart(self.chart, "ru")
        self.assertEqual(twin, os.path.join(self.folder.name, "Иван - Тихий дом" + ROMANIZED_SUFFIX + ".txt"))
        lines = self._read(twin)
        self.assertEqual(lines[1], "#TITLE:Тихий дом" + ROMANIZED_SUFFIX)
        # the text of the notes only: types, beats, lengths and pitches stay
        self.assertEqual(lines[6:12], [": 0 4 5 Ti", ": 4 4 7 khiy", "* 8 2 9  dom", "- 12", "F 14 2 0  ~",
                                      "R 16 2 0  Yeye"])
        self.assertEqual([line for line in lines if line.startswith("#") and "TITLE" not in line],
                         [line for line in self._read(self.chart) if line.startswith("#") and "TITLE" not in line])

    def test_the_chart_itself_is_not_changed(self):
        self._write(CHART)
        romanized_chart(self.chart, "ru")
        self.assertEqual("\n".join(self._read(self.chart)), CHART)

    def test_a_chart_in_latin_letters_has_no_twin(self):
        self._write(CHART.replace("Ти", "Ti").replace("хий", "khiy").replace(" дом", " dom").replace("Ее", "Ee")
                    .replace("Тихий дом", "Tikhiy dom").replace("Иван", "Ivan"))
        self.assertIsNone(romanized_chart(self.chart))
        self.assertEqual(os.listdir(self.folder.name), [os.path.basename(self.chart)])

    def test_line_ends_of_the_chart_stay(self):
        self._write(CHART, "\r\n")
        lines = self._read(romanized_chart(self.chart, "ru"))
        self.assertTrue(all(line.endswith("\r") for line in lines[:-1]))
        self.assertEqual(lines[1], "#TITLE:Тихий дом" + ROMANIZED_SUFFIX + "\r")
        self.assertEqual(lines[6], ": 0 4 5 Ti\r")

    def test_writing_prints_where_and_says_when_nothing_is_written(self):
        self._write(CHART)
        self.assertIsNotNone(write_romanized_chart(self.chart, "ru"))
        self._write("#TITLE:x\n: 0 4 5 La\nE\n")
        self.assertIsNone(write_romanized_chart(self.chart))


if __name__ == "__main__":
    unittest.main()
