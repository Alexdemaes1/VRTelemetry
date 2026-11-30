"""Sesiones sintéticas con paquetes en el mismo formato que el cliente XR."""

from math import hypot, sin

GLYPHS = {
    "0": [[(.52, .97), (.29, .90), (.15, .69), (.13, .39), (.23, .15), (.46, .06),
           (.69, .14), (.84, .39), (.86, .69), (.75, .9), (.52, .97)]],
    "1": [[(.28, .76), (.55, .96), (.53, .12)], [(.26, .10), (.79, .10)]],
    "2": [[(.18, .77), (.26, .91), (.50, .97), (.73, .88), (.82, .72), (.72, .55),
           (.43, .31), (.18, .11), (.85, .11)]],
    "3": [[(.18, .85), (.38, .96), (.67, .94), (.78, .80), (.69, .66), (.45, .58),
           (.69, .53), (.81, .36), (.75, .19), (.53, .08), (.29, .11), (.16, .23)]],
    "4": [[(.63, .95), (.15, .40), (.85, .40)], [(.64, .94), (.64, .12)]],
    "5": [[(.81, .94), (.28, .94), (.21, .56), (.45, .64), (.68, .57),
           (.80, .40), (.74, .21), (.54, .09), (.32, .10), (.16, .20)]],
    "6": [[(.75, .91), (.53, .96), (.31, .82), (.16, .58), (.16, .30),
           (.29, .13), (.49, .08), (.70, .19), (.78, .38), (.64, .53), (.41, .54), (.17, .38)]],
    "7": [[(.14, .91), (.40, .94), (.82, .93), (.68, .74), (.55, .53), (.44, .31), (.37, .09)]],
    "8": [[(.48, .57), (.26, .7), (.21, .84), (.34, .95), (.57, .96), (.75, .85), (.72, .70),
           (.51, .57), (.29, .48), (.17, .33), (.19, .20), (.37, .09), (.60, .09),
           (.80, .20), (.79, .36), (.64, .47), (.48, .57)]],
    "9": [[(.78, .68), (.68, .89), (.46, .96), (.25, .85), (.18, .68), (.28, .52),
           (.49, .47), (.72, .57), (.78, .72), (.76, .41), (.63, .20), (.40, .09)]],
}

# (dígito dibujado, teclas pulsadas). Dos 7 y dos 2 son muestras distintas.
SESSIONS = {
    "DEMO-01": [("7", "77"), ("2", "2"), ("4", "14"), ("0", "0"), ("1", "1"), ("3", "3")],
    "DEMO-02": [("5", "5"), ("6", "6"), ("8", "88"), ("9", "99"), ("2", "2"), ("7", "37")],
}


def stroke_samples(vertices, variant: int):
    samples = [vertices[0]]
    # Más muestras en los tramos largos, con pequeñas variaciones de profundidad.
    for (x0, y0), (x1, y1) in zip(vertices, vertices[1:]):
        steps = max(2, round(hypot(x1 - x0, y1 - y0) * (18 + variant % 5)))
        for step in range(1, steps + 1):
            phase = (step / steps) ** 1.12
            samples.append((x0 + (x1 - x0) * phase, y0 + (y1 - y0) * phase))
    size = .39 + .017 * (variant % 4)
    offset = .015 * (variant % 3 - 1)
    for i, (x, y) in enumerate(samples):
        z = -.70 + .03 * sin(i / 12 + variant) + .013 * sin(i / 5)
        yield {
            "x": round((x - .5) * size + offset, 5),
            "y": round(1.16 + y * size + offset, 5),
            "z": round(z, 5),
        }


def demo_packets():
    server_epoch = 1_795_993_200
    for device_number, (device_id, examples) in enumerate(SESSIONS.items(), 1):
        session_id = f"demo-{device_number:02d}"
        hand = "right" if device_number == 1 else "left"
        t = 0
        seq = 0
        event_number = 0

        def make_event(event_type, **fields):
            nonlocal event_number
            event_number += 1
            return {"type": event_type, "n": event_number, "t": t, "hand": hand, **fields}

        def make_packet(ink=False, tip=None, events=()):
            nonlocal seq
            seq += 1
            controllers = {hand: {"tx": tip["x"], "ty": tip["y"], "tz": tip["z"], "ink": ink}} if tip else {}
            return {
                "device_id": device_id, "session_id": session_id, "seq": seq, "t": t,
                "server_time": server_epoch + 90 * (device_number - 1) + t / 1000,
                "controllers": controllers, "events": list(events),
            }

        for variant, (digit, presses) in enumerate(examples, 1):
            t += 480
            for vertices in GLYPHS[digit]:
                points = list(stroke_samples(vertices, variant + device_number))
                for index, tip in enumerate(points):
                    t += 15 + (index + variant) % 5
                    if index == 0:
                        yield make_packet(True, tip, [make_event("stroke_start", tip=tip)])
                    elif index == len(points) - 1:
                        yield make_packet(False, tip, [make_event("stroke_end", tip=tip)])
                    else:
                        yield make_packet(True, tip)
                t += 110
            for label in presses:
                t += 180
                yield make_packet(events=[make_event("label", label=label), make_event("clear", reason="label")])

        if device_number == 2:
            # Un intento borrado antes de seleccionar el número.
            t += 320
            points = list(stroke_samples(GLYPHS["1"][0], 14))[:5]
            yield make_packet(True, points[0], [make_event("stroke_start", tip=points[0])])
            for tip in points[1:]:
                t += 21
                yield make_packet(True, tip)
            t += 20
            yield make_packet(False, points[-1], [make_event("stroke_end", tip=points[-1])])
            t += 100
            yield make_packet(events=[make_event("clear", reason="keyboard")])
