import numpy as np

from scripts.acoustic_analysis import frame_signal, highpass_fft, segment_states


def test_frame_parameters_at_16khz():
    frames = frame_signal(np.zeros(32000), 400, 160)
    assert frames.shape == (198, 400)


def test_highpass_removes_dc_and_retains_audio_tone():
    rate = 16000
    t = np.arange(rate) / rate
    x = 0.2 + np.sin(2 * np.pi * 1000 * t)
    y = highpass_fft(x, rate)
    assert abs(y.mean()) < 1e-10
    assert np.sqrt(np.mean(y * y)) > 0.6


def test_segmentation_keeps_three_explicit_states():
    rate = 16000
    rng = np.random.default_rng(4)
    x = np.r_[rng.normal(0, .001, rate), rng.normal(0, .03, rate)]
    result = segment_states(x, rate)
    assert set(result["states"]) <= {"quiet", "uncertain", "target"}
    assert np.mean(result["states"][:50] == "quiet") > 0.8
    assert np.mean(result["states"][-50:] == "target") >= 0.8
