"""Conversão entre azimute verdadeiro da antena e curso mecânico."""
import math


# Firmware PU2PTU 1.2: calibração nominal e limiares de liberação.
PU2PTU_TRAVEL = (-4.09, 364.09)


def antenna_azimuth(position, offset):
    return (position + offset) % 360


def angular_difference(first, second):
    return abs((first - second + 180) % 360 - 180)


def mechanical_target(azimuth, offset, travel, current=None, *, bidirectional=False, step=.001):
    """Escolhe o ângulo mecânico atingível com menor deslocamento linear."""
    low, high = travel
    if low > high:
        return None
    headings = (azimuth, azimuth + 180) if bidirectional else (azimuth,)
    candidates = []
    for heading in headings:
        base = (heading - offset) % 360
        for turn in range(math.ceil((low - base - step / 2) / 360),
                          math.floor((high - base + step / 2) / 360) + 1):
            candidate = round(round((base + 360 * turn) / step) * step, 3)
            if low <= candidate <= high:
                candidates.append(candidate)
    if current is None:
        # Sem telemetria, prefira a primeira direção na volta nominal.
        nominal = (azimuth - offset) % 360
        return min(candidates, key=lambda angle: (angular_difference(angle, nominal),
                                                  abs(angle - nominal)), default=None)
    return min(candidates, key=lambda angle: abs(angle - current), default=None)
