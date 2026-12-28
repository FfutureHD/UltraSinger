"""Tests for lyrics language identification (modules.Speech_Recognition.text_language).

All texts are invented for the test; no real song lyrics are used.
"""

import pytest

from modules.Speech_Recognition.text_language import (
    can_be_told,
    check_lyrics_language,
    describe_languages,
    detect_text_language,
    guess_gives_way,
    language_of_larger_part,
    language_shares,
    language_to_name,
    line_script,
    lyrics_language_mismatch,
)

EN = ("[00:01.00] I walk along the river and I think of you, the night is cold but you are "
      "still here with me, and when the morning comes we will be free, oh I know it's true, "
      "we never stop, it's all for you and me, so take my hand and let us go now ") * 2
DE = ("[00:01.00] Ich gehe durch die Stadt und denke nur an dich, die Nacht ist kalt doch du bist "
      "immer noch bei mir, und wenn der Morgen kommt dann sind wir frei, ich weiß es ja, "
      "wir hören nicht auf, das ist alles nur für dich und mich, komm mit mir ") * 2
IT = ("Cammino lungo il fiume e penso a te, la notte è fredda ma tu sei ancora qui con me, "
      "e quando arriva il giorno non ho più paura, io lo so che sei la mia vita, "
      "non dire niente ma resta con me per sempre ") * 2
ES = ("Camino por el río y pienso en ti, la noche es fría pero tú estás aquí conmigo, "
      "y cuando llega el día no tengo miedo, yo sé que eres mi vida, "
      "no digas nada pero quédate conmigo para siempre ") * 2


class TestDetect:
    @pytest.mark.parametrize("text, lang", [(EN, "en"), (DE, "de"), (IT, "it"), (ES, "es")])
    def test_languages(self, text, lang):
        assert detect_text_language(text) == lang

    def test_too_short_is_unknown(self):
        assert detect_text_language("I love you") is None

    def test_scripts(self):
        assert detect_text_language("こんにちは、世界。今日はいい天気ですね。") == "ja"
        assert detect_text_language("你好世界，今天天气很好，我们一起去公园吧。") == "zh"
        assert detect_text_language("Привет мир, сегодня хорошая погода, пойдём гулять.") == "ru"

    def test_lrc_timestamps_ignored(self):
        assert detect_text_language("[00:12.34]" + EN) == "en"

    def test_ambiguous_text_is_unknown(self):
        mixed = EN[: len(EN) // 2] + DE[: len(DE) // 2]
        assert detect_text_language(mixed) is None


class TestMismatch:
    def test_same_language(self):
        assert lyrics_language_mismatch(DE, "de") is None

    def test_other_language(self):
        assert lyrics_language_mismatch(EN, "de") == "en"

    def test_unknown_sung_language_not_judged(self):
        assert lyrics_language_mismatch(EN, "fi") is None
        assert lyrics_language_mismatch(EN, None) is None

    def test_sibling_languages_not_reported(self):
        assert lyrics_language_mismatch(ES, "pt") is None

    def test_region_codes(self):
        assert lyrics_language_mismatch(DE, "de-AT") is None


class TestCheckLyricsLanguage:
    def test_matching_lyrics_used(self):
        assert check_lyrics_language(DE, "de", language_is_confident=True) == (True, None)

    def test_confident_language_rejects_other_version(self):
        # sung in German with a confident detection -> English lyrics are another version
        assert check_lyrics_language(EN, "de", language_is_confident=True) == (False, "en")

    def test_weak_guess_keeps_lyrics_and_reports(self):
        # uncertain detection said Spanish, the lyrics are clearly Italian:
        # either side may be wrong, so the lyrics are kept and the other language reported
        assert check_lyrics_language(IT, "es", language_is_confident=False) == (True, "it")

    def test_unclear_lyrics_change_nothing(self):
        assert check_lyrics_language("la la la", "en", language_is_confident=False) == (True, None)

    def test_lyrics_in_two_languages_stay_from_a_fifth_of_the_sung_one(self):
        mostly_english = _lyrics(EN_LINES * 3, DE_LINES)  # 23 % German
        assert check_lyrics_language(mostly_english, "de", language_is_confident=True) == (True, None)
        less = _lyrics(EN_LINES * 4, DE_LINES)  # 18 %
        assert check_lyrics_language(less, "de", language_is_confident=True) == (False, "en")

    @pytest.mark.parametrize("sung", ["en", "de", "nl", "es", "it"])
    def test_danish_and_norwegian_lyrics_of_another_version_are_left_out(self, sung):
        # both languages have nearly the same function words, and "i", "for" and "en" are words of others too
        for lines, language in ((DA_LINES, "da"), (NO_LINES, "no")):
            assert check_lyrics_language(_lyrics(lines), sung, language_is_confident=True) == (False, language)

    def test_a_song_partly_in_a_language_known_by_its_script(self):
        assert check_lyrics_language(_lyrics(EN_LINES * 2, KO_LINES * 2), "ko", True) == (True, None)
        assert check_lyrics_language(_lyrics(EN_LINES), "ko", True) == (False, "en")


EN_LINES = ["I walk along the river and I think of you", "the night is cold but you are still with me",
            "and when the morning comes we will be free", "it is all for you and me my love",
            "take my hand and never let it go"]
DE_LINES = ["ich gehe durch die Stadt und denke an dich", "die Nacht ist kalt doch du bist bei mir",
            "und wenn der Morgen kommt sind wir frei", "das ist alles nur für dich und mich",
            "nimm meine Hand und lass mich nicht los"]
FR_LINES = ["je marche dans la ville et je pense à toi", "la nuit est froide mais tu es avec moi",
            "et quand le matin vient nous sommes libres", "tout est pour toi et pour moi mon amour",
            "prends ma main et ne me laisse pas"]
KO_LINES = ["나는 너를 생각해 오늘도", "밤은 춥지만 너는 여기 있어", "아침이 오면 우리는 자유로워"]
JA_LINES = ["川のそばを歩いて君を思う", "夜は寒いけど君はここにいる", "朝が来たら僕らは自由になる"]
FI_LINES = ["Minä kävelen kotiin yöllä yksin", "ja tuuli on kylmä ja talvi on tullut",
            "me olemme täällä ja sinä olet poissa", "en tiedä mitä sanoa kun aamu on harmaa",
            "se on vain unta ja minä odotan", "mutta sinä et tule koskaan takaisin",
            "anna minun mennä pois täältä", "kaikki on ohi nyt ja minä tiedän sen"]
# Ordinary lines full of words that are English too ("me", "on", "a", "is")
FI_LIKE_ENGLISH = ["me on kuljettu tämä tie", "me on nähty meren jää", "se on niin kuin uni vain", "joka on jo unohdettu",
                   "me on odotettu kevättä", "me on laulettu sateessa", "se on niin kuin uni vain", "joka on jo unohdettu"]
HU_LIKE_ENGLISH = ["a tenger is kék, a homok is meleg", "a hajó is elment, a madár is alszik", "a szívem is nehéz",
                   "a házban is csend van, a kertben is", "a tegnap is elmúlt, a holnap is messze",
                   "a kapu is zárva, a lámpa is kialudt", "a hold a ház fölött áll, a kút a kert végén"]
DA_LINES = ["jeg går en tur i byen og tænker på dig", "det er koldt i nat men du er her hos mig",
            "og når solen står op er vi fri", "alt er for dig og ikke for mig",
            "vi sidder på en bænk ved havnen", "hvad skal jeg sige til dig nu"]
NO_LINES = ["jeg går en tur i byen og tenker på deg", "det er kaldt i natt men du er her hos meg",
            "og når solen står opp er vi fri", "alt er for deg og ikke for meg",
            "vi sitter på en benk ved havnen", "hva skal jeg si til deg nå"]


def _lyrics(*parts):
    """Synced lyrics of these lines."""
    return "\n".join(f"[00:{n:02d}.00] {line}" for n, line in enumerate(sum(parts, [])))


def _percent(shares):
    return {language: round(100 * share) for language, share in shares.items()}


class TestLanguageShares:
    def test_two_languages_told_by_their_function_words(self):
        shares = language_shares(EN_LINES + DE_LINES, "de")
        assert set(shares) == {"en", "de"} and sum(shares.values()) == pytest.approx(1)
        assert shares == language_shares(EN_LINES + DE_LINES, "en")

    def test_a_song_in_one_language(self):
        assert language_shares(EN_LINES, "en") == {"en": 1.0}
        assert language_shares(EN_LINES, None) == {"en": 1.0}

    def test_no_lines_no_shares(self):
        assert language_shares([], "en") == {}
        assert language_shares(["...", "~"], "en") == {}

    def test_lines_without_a_function_word_count_in_the_total_only(self):
        assert _percent(language_shares(["take my hand and go", "la la la la la"], "en")) == {"en": 50, None: 50}

    def test_a_few_lines_that_read_as_another_language_are_none(self):
        # "no" and "me" are Spanish too, "oh" is a sound: not enough words to be clearly Spanish
        assert "es" not in language_shares(EN_LINES + ["no me", "oh no no"], "en")
        # nor are a few that are in it
        assert "it" not in language_shares(EN_LINES + ["per questo ho tutto"], "en")

    def test_sounds_are_in_no_language(self):
        assert "en" not in language_shares(DE_LINES + ["oh", "oh oh yeah", "la la la"] * 10, "de")

    @pytest.mark.parametrize("song, lines", [("ko", KO_LINES), ("ja", JA_LINES), ("zh", ["你好世界今天天气很好"]),
                                             ("yue", ["你好世界今天天气很好"]), ("sr", ["ноћ је хладна"]),
                                             ("uk", ["ніч холодна"]), ("bg", ["нощта е студена"]),
                                             ("el", ["η νύχτα είναι κρύα"]), ("th", ["คืนนี้หนาว"]),
                                             ("he", ["הלילה קר"]), ("fa", ["شب سرد است"]), ("ar", ["الليل بارد"])])
    def test_the_script_of_the_songs_language(self, song, lines):
        assert set(language_shares(EN_LINES + lines, song)) == {"en", song}

    @pytest.mark.parametrize("line, language", [
        # (Russian by "ы э ё")
        ("ночь холодна, но ты со мной", "ru"), ("ніч холодна, та ти зі мною", "uk"), ("ноћ је хладна", "sr"),
        ("ноч халодная, але ў сэрцы", "be"), ("нощта ъгъл", "bg"), ("شب سرد است و تو پیش منی", "fa"),
        ("الليل بارد وأنت في المدينة", "ar"), ("나는 너를 생각해", "ko"), ("川のそばを歩いて", "ja"),
        ("η νύχτα είναι κρύα", "el"), ("คืนนี้หนาว", "th"), ("הלילה קר", "he"),
        # no letter of its own: not told
        ("нощта е студена", None)])
    def test_a_script_the_songs_language_is_not_written_in(self, line, language):
        assert set(language_shares(EN_LINES + [line], "en")) == {"en", language}

    def test_characters_count_two_as_a_word(self):
        # 46 words of English, 92 characters
        shares = language_shares([*EN_LINES, *["你好世界"] * 23], "zh")
        assert _percent(shares) == {"en": 50, "zh": 50}

    def test_japanese_lines_in_kanji_only_are_japanese(self):
        assert set(language_shares(JA_LINES + ["東京夜空"], "en")) == {"ja"}

    def test_a_language_without_function_words_here_keeps_its_unclear_lines(self):
        shares = language_shares(FI_LINES + EN_LINES, "fi")
        assert set(shares) == {"fi", "en"} and shares["fi"] > 0.4
        # Finnish alone is no other language ("me" and "on" are English words, "ja" and "se" of others)
        assert language_shares(FI_LINES, "fi") == {"fi": 1.0}

    @pytest.mark.parametrize("hook", ["ho ho ho, ho ho ho", "do do do, da da da", "ra ta ta ta", "dum di dum di dum",
                                      "po po po po", "ne ne ne ne", "hey ho, hey ho",
                                      # one word of three letters is not enough either
                                      "che che che che", "nur nur nur nur"])
    def test_a_hook_is_no_other_language(self, hook):
        # ("ho" is Italian, "do" and "da" Portuguese, "ta" French, "po" Polish, "ne" Turkish)
        shares = language_shares(EN_LINES + [hook] * 12, "en")
        assert set(shares) <= {"en", None} and language_to_name(shares, "en") == "en"

    def test_other_languages_with_english_words_are_not_english(self):
        assert language_shares(FI_LIKE_ENGLISH, "fi") == {"fi": 1.0}
        assert language_shares(HU_LIKE_ENGLISH, "hu") == {"hu": 1.0}

    @pytest.mark.parametrize("song, verse, chorus", [
        # "die", "was", "wie", "den", "der" and "mit" are function words in the German list only
        ("nl", ["ik zat aan het raam en ik heb gewacht", "mijn moeder las een boek voor ons", "het was niet van jou"],
         ["wie was die man, wie was die man", "die nacht was lang, die nacht was koud"]),
        ("da", ["jeg har ikke set dig siden da", "og det er koldt i nat ved havnen", "vi har en båd som ikke sejler"],
         ["mit hjerte og mit eneste", "den nat der aldrig ender", "den vej der bort mig sender"]),
        ("no", ["jeg har ikke sett deg siden da", "og det er kaldt i natt ved havnen", "vi har en båt som ikke går"],
         ["den dagen der, den dagen der", "den lyse natten, der vi stod"]),
        ("en", ["I know that you are not the one for me", "and we will be all right when it is over"],
         ["die young, the night was hot", "die young, he was the last", "she was his, he was hers"])])
    def test_words_that_are_german_too_are_no_german(self, song, verse, chorus):
        lines = verse + chorus * 6
        shares = language_shares(lines, song)
        assert set(shares) <= {song, None} and language_to_name(shares, song) == song
        # nor are they while the language is not sure: a right guess does not give way to German
        assert not guess_gives_way(_lyrics(lines), song, "de")

    def test_german_beside_dutch(self):
        nl_lines = ["ik zat aan het raam en ik heb gewacht", "de nacht was koud maar jij was er niet",
                    "het is niet van mij en ook niet van jou", "wat zijn we nog als jij er niet bent"]
        assert set(language_shares(nl_lines + DE_LINES, "nl")) == {"nl", "de"}
        assert set(language_shares(nl_lines + DE_LINES, "de")) == {"nl", "de"}

    def test_spanish_beside_italian(self):
        # "non" and "qui" do not make the Italian lines French, which has the Spanish "que" too
        it_lines = ["non so chi sei ma resta qui con me", "la notte è fredda e io ti aspetto", "qui il mare non dorme mai"]
        es_lines = ["yo sé que el mar se va", "el sol se va y yo me voy por el mar", "tu luz es mi sol y yo te sigo",
                    "que el mar te lleve y no te olvide"]
        assert set(language_shares(it_lines + es_lines, "it")) == {"it", "es"}

    def test_a_song_half_in_norwegian(self):
        assert set(language_shares(EN_LINES + NO_LINES, "en")) == {"en", "no"}
        assert set(language_shares(EN_LINES + NO_LINES, "da")) == {"en", "da"}  # as good as the same here

    def test_a_region_or_an_older_code_is_no_other_language(self):
        assert language_shares(DE_LINES, "de-AT") == {"de": 1.0}
        assert language_shares(["הלילה קר"], "iw") == {"he": 1.0}
        assert language_shares(NO_LINES, "nn") == {"no": 1.0}


class TestGuessGivesWay:
    def test_to_the_language_of_the_lyrics(self):
        assert guess_gives_way(_lyrics(EN_LINES), "ja", "en")

    def test_not_when_the_lyrics_are_in_the_language_of_the_guess(self):
        assert not guess_gives_way(_lyrics(DE_LINES), "de", "en")
        assert not guess_gives_way(_lyrics(JA_LINES), "ja", "en")

    def test_not_to_a_language_the_lyrics_do_not_have(self):
        # Finnish has no function words here: the lyrics only say that they are not English
        assert not guess_gives_way(_lyrics(FI_LINES), "fi", "en")
        assert not guess_gives_way(_lyrics(FI_LIKE_ENGLISH), "fi", "en")
        assert not guess_gives_way(_lyrics(HU_LIKE_ENGLISH), "hu", "en")

    def test_from_english_that_the_lyrics_only_look_like(self):
        assert detect_text_language(_lyrics(HU_LIKE_ENGLISH)) == "en"
        assert guess_gives_way(_lyrics(HU_LIKE_ENGLISH), "en", "hu")

    def test_an_english_line_does_not_make_the_others_english(self):
        # One of ten; "me" and "on" stand in five of the Finnish lines
        assert not guess_gives_way(_lyrics(FI_LINES, ["me and you in the rain"], FI_LINES[2:5]), "fi", "en")

    def test_to_norwegian(self):
        for guess in ("en", "ja", "cy", "nn"):
            assert guess_gives_way(_lyrics(NO_LINES), guess, "no")

    def test_finnish_lyrics_with_an_english_part(self):
        # each has more than a fifth of the words
        assert guess_gives_way(_lyrics(FI_LINES, EN_LINES[:4]), "fi", "en")

    def test_from_a_fifth_of_the_words_on(self):
        assert guess_gives_way(_lyrics(DE_LINES * 2, EN_LINES), "ja", "en")
        assert not guess_gives_way(_lyrics(DE_LINES * 6, EN_LINES), "ja", "en")

    def test_to_a_language_that_cannot_be_told(self):
        assert guess_gives_way(_lyrics(FI_LINES), "et", "fi")

    def test_not_to_a_close_language_in_the_same_script(self):
        assert not guess_gives_way("[00:01.00] ніч холодна, та ти зі мною", "uk", "ru")
        assert guess_gives_way("[00:01.00] ночь холодна, ты со мной", "uk", "ru")

    def test_lines_in_three_scripts(self):
        # (most letters are Chinese, but no line is mostly in them)
        assert not guess_gives_way("[00:01.00] love愛愛 사랑해요\n[00:02.00] 愛愛愛愛 사랑해요", "ja", "en")


class TestLanguageOfLargerPart:
    def test_a_korean_song_that_is_mostly_english(self):
        assert language_of_larger_part(_lyrics(EN_LINES * 2, KO_LINES * 2), "ko") == "en"

    def test_an_english_song_that_is_mostly_japanese(self):
        assert language_of_larger_part(_lyrics(JA_LINES * 3, EN_LINES[:2]), "en") == "ja"

    def test_not_for_the_smaller_part(self):
        assert language_of_larger_part(_lyrics(EN_LINES[:1], KO_LINES * 2), "ko") is None

    def test_not_in_the_same_script(self):
        assert language_of_larger_part(_lyrics(EN_LINES * 2, DE_LINES), "de") is None

    def test_not_for_lyrics_in_one_language(self):
        assert language_of_larger_part(_lyrics(EN_LINES), "ko") is None
        assert language_of_larger_part(_lyrics(KO_LINES), "ko") is None
        assert language_of_larger_part("", "ko") is None
        # Korean lyrics with a hook are not in Italian too
        assert language_of_larger_part(_lyrics(KO_LINES * 3, ["ho ho ho, ho ho ho"] * 3), "it") is None

    def test_not_when_the_language_of_the_part_is_not_told(self):
        # Japanese in Latin letters beside a line in its own script
        romaji = ["hitori de machi wo aruite", "yoru wa samui kedo", "asa ga kitara bokura wa"] * 2
        assert language_of_larger_part(_lyrics(romaji, JA_LINES[:2]), "ja") is None


class TestLanguageToName:
    def test_the_language_that_is_not_english_from_a_quarter_on(self):
        assert language_to_name({"en": 0.7, "ko": 0.25, None: 0.05}, "en") == "ko"
        assert language_to_name({"en": 0.7, "ko": 0.24, None: 0.06}, "en") == "en"

    def test_the_larger_of_two_that_are_not_english(self):
        assert language_to_name({"en": 0.4, "fr": 0.32, "es": 0.28}, "en") == "fr"

    def test_else_the_one_with_the_most_words(self):
        assert language_to_name({"fr": 0.2, "en": 0.1, None: 0.7}, "en") == "fr"
        assert language_to_name({"en": 0.9, "de": 0.1}, "de") == "en"

    def test_the_language_stays_when_nothing_is_told(self):
        assert language_to_name({}, "en") == "en"
        assert language_to_name({None: 1.0}, "de") == "de"

    def test_the_language_stays_as_it_was_written(self):
        assert language_to_name({"pt": 1.0}, "pt-BR") == "pt-BR"
        assert language_to_name({"he": 1.0}, "iw") == "iw"
        assert language_to_name({"es": 1.0}, "pt") == "pt"
        assert language_to_name({"zh": 1.0}, "yue") == "yue"

    def test_a_language_that_cannot_be_told_from_the_chart_stays(self):
        # Finnish has no function words here; Japanese in Latin letters none of its own
        assert language_to_name({"en": 0.3, None: 0.7}, "fi") == "fi"
        assert language_to_name({"en": 1.0}, "ja") == "ja"

    def test_with_the_shares_of_a_chart(self):
        for song, lines in (("fi", FI_LINES), ("de", DE_LINES), ("ko", KO_LINES)):
            assert language_to_name(language_shares(lines, song), song) == song
        assert language_to_name(language_shares(EN_LINES + FR_LINES, "en"), "en") == "fr"
        assert language_to_name(language_shares(EN_LINES * 2 + KO_LINES * 3, "en"), "en") == "ko"


class TestDescribeLanguages:
    def test_a_mixed_song(self):
        assert describe_languages({"en": 0.57, "ko": 0.29, None: 0.14}, "en", "ko") \
            == "English 57%, Korean 29% (14% unclear), aligned as English, #LANGUAGE Korean"
        assert describe_languages({"de": 0.8, "en": 0.2}, "de", "de") \
            == "German 80%, English 20%, aligned as German, #LANGUAGE German"

    def test_nothing_of_a_song_in_one_language(self):
        assert describe_languages({"de": 0.8, None: 0.2}, "de", "de") is None
        assert describe_languages({"pt": 1.0}, "pt-BR", "pt-BR") is None
        assert describe_languages({None: 1.0}, "fi", "fi") is None

    def test_a_chart_that_names_another_language_than_the_one_aligned_in(self):
        assert describe_languages({"en": 1.0}, "de", "en") == "English 100%, aligned as German, #LANGUAGE English"


def test_which_languages_can_be_told():
    assert all(can_be_told(language) for language in ("en", "pt-BR", "ko", "ja", "fa", "th", "el", "he", "bg"))
    assert not any(can_be_told(language) for language in ("fi", "hu", "hr", "", None))


def test_the_script_of_a_line():
    assert [line_script(text) for text in ("you and me", "привет you", "사랑해", "川", "...", "")] \
        == ["LATIN", "CYRILLIC", "HANGUL", "CJK", None, None]
