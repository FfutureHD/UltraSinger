"""The GUI hands the duet option over; its Hugging Face token goes through the environment."""

from gui.config import _is_secret_key
from gui.ultrasinger_runner import HF_TOKEN_ENV, SECRET_OPTIONS, UltraSingerRunner


def test_the_token_is_a_secret_of_the_config_and_of_the_command_line():
    assert _is_secret_key("hf_token")
    assert "--hf_token" in SECRET_OPTIONS


def test_the_token_goes_by_the_environment_and_only_for_a_duet():
    runner = UltraSingerRunner.__new__(UltraSingerRunner)
    assert runner.build_env({"duet": True, "hf_token": "hf_x"})[HF_TOKEN_ENV] == "hf_x"
    assert HF_TOKEN_ENV not in runner.build_env({"duet": False, "hf_token": "hf_x"})
    assert HF_TOKEN_ENV not in runner.build_env({"duet": True, "hf_token": ""})
