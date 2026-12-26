"""Pure-Python stereo 48kHz WAV procedural forest soundscape synthesizer (zero audio samples)."""

import math
import random
import struct
import wave


def synthesize_forest_soundtrack(output_wav: str, duration_sec: float = 30.0, sample_rate: int = 48000, seed: int = 20261223) -> str:
    """Generate a 48kHz 16-bit stereo forest soundtrack (wind gusts, footsteps, birdsong, warm sunset pad)."""
    rng = random.Random(seed + 909)
    n_samples = int(duration_sec * sample_rate)

    # Pre-plan distant Pacific-Northwest bird calls
    bird_events = []
    t_b = 1.6
    while t_b < duration_sec - 2.0:
        notes = rng.randint(2, 4)
        base_f = rng.uniform(2300.0, 3500.0)
        pan = rng.uniform(-0.75, 0.75)
        for ni in range(notes):
            bird_events.append((t_b + ni * rng.uniform(0.11, 0.16), base_f * rng.uniform(0.92, 1.15), rng.choice([1.22, 0.84]), pan))
        t_b += rng.uniform(2.6, 5.2)

    # Footstep timestamps synced to 0.82 Hz walk stride (2 steps per cycle = 1.64 steps/sec)
    step_period = 1.0 / (0.82 * 2.0)
    step_times = [0.35 + k * step_period for k in range(int(duration_sec / step_period))]
    step_idx = 0

    # Pink-noise filter state (Paul Kellet 7-pole approximation) for L & R canopy wind
    bL = [0.0] * 7
    bR = [0.0] * 7
    lpL = lpR = 0.0

    # Harmonic pad phases (Dmaj9 -> warm Aadd9 sunset glide)
    pad_base = [146.83, 220.0, 277.18, 329.63]
    pad_end  = [110.00, 164.81, 220.0, 277.18]
    pad_ph = [0.0] * 4

    frames = bytearray(n_samples * 4)  # 2 channels * 2 bytes (int16)
    two_pi = math.tau

    for i in range(n_samples):
        t = i / sample_rate
        u = t / duration_sec

        # 1. Stereo Pink-Noise Canopy Wind with slow organic breathing gusts
        wL = rng.uniform(-1.0, 1.0)
        wR = rng.uniform(-1.0, 1.0)
        bL[0] = 0.99886 * bL[0] + wL * 0.0555179
        bL[1] = 0.99332 * bL[1] + wL * 0.0750759
        bL[2] = 0.96900 * bL[2] + wL * 0.1538520
        bL[3] = 0.86650 * bL[3] + wL * 0.3104856
        bL[4] = 0.55000 * bL[4] + wL * 0.5329522
        bL[5] = -0.7616 * bL[5] - wL * 0.0168980
        pinkL = (bL[0] + bL[1] + bL[2] + bL[3] + bL[4] + bL[5] + bL[6] + wL * 0.5362) * 0.04
        bL[6] = wL * 0.115926

        bR[0] = 0.99886 * bR[0] + wR * 0.0555179
        bR[1] = 0.99332 * bR[1] + wR * 0.0750759
        bR[2] = 0.96900 * bR[2] + wR * 0.1538520
        bR[3] = 0.86650 * bR[3] + wR * 0.3104856
        bR[4] = 0.55000 * bR[4] + wR * 0.5329522
        bR[5] = -0.7616 * bR[5] - wR * 0.0168980
        pinkR = (bR[0] + bR[1] + bR[2] + bR[3] + bR[4] + bR[5] + bR[6] + wR * 0.5362) * 0.04
        bR[6] = wR * 0.115926

        gustL = 0.045 + 0.038 * math.sin(t * 0.42)
        gustR = 0.045 + 0.038 * math.sin(t * 0.35 + 1.4)
        lpL += (pinkL - lpL) * gustL
        lpR += (pinkR - lpR) * gustR
        sigL = lpL * 1.45
        sigR = lpR * 1.45

        # 2. Warm cinematic ambient harmonic pad swelling smoothly toward sunset
        pad_env = 0.055 + 0.045 * math.sin(u * math.pi)
        pad_val = 0.0
        for pi in range(4):
            freq = pad_base[pi] + (pad_end[pi] - pad_base[pi]) * max(0.0, (u - 0.35) / 0.65)
            pad_ph[pi] += two_pi * freq / sample_rate
            pad_val += math.sin(pad_ph[pi]) * (0.42 if pi == 0 else 0.20)
        sigL += pad_val * pad_env
        sigR += pad_val * pad_env * 0.96

        # 3. Subtle soft footsteps on damp redwood trail dirt
        while step_idx < len(step_times) and t > step_times[step_idx] + 0.11:
            step_idx += 1
        if step_idx < len(step_times):
            dt_s = t - step_times[step_idx]
            if 0.0 <= dt_s <= 0.10:
                env = math.sin((dt_s / 0.10) * math.pi) * math.exp(-dt_s * 18.0)
                crunch = (rng.uniform(-1.0, 1.0) * 0.075 + math.sin(dt_s * 380.0) * 0.035) * env
                sigL += crunch
                sigR += crunch

        # 4. Distant stereo birdsong chirps
        for bt, bf, bmul, bpan in bird_events:
            dt_b = t - bt
            if 0.0 <= dt_b <= 0.095:
                f_cur = bf * (1.0 + (bmul - 1.0) * (dt_b / 0.095))
                env = math.sin((dt_b / 0.095) * math.pi) * 0.038
                chirp = math.sin(two_pi * f_cur * dt_b) * env
                sigL += chirp * (0.5 - 0.45 * bpan)
                sigR += chirp * (0.5 + 0.45 * bpan)

        # Gentle fade-in (1.0s) and fade-out (1.5s)
        fade = 1.0
        if t < 1.0:
            fade = t
        elif t > duration_sec - 1.5:
            fade = max(0.0, (duration_sec - t) / 1.5)

        vL = max(-32767, min(32767, int(math.tanh(sigL * fade * 1.35) * 30000)))
        vR = max(-32767, min(32767, int(math.tanh(sigR * fade * 1.35) * 30000)))
        struct.pack_into("<hh", frames, i * 4, vL, vR)

    with wave.open(output_wav, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(frames)

    return output_wav
