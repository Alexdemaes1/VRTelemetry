"""Segmentación de dibujos etiquetados y exportación de sus muestras."""

import csv
import io
import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone


HANDS = ('left', 'right')
DEVICE_ID = re.compile(r'[A-Za-z0-9_-]{1,20}')
SESSION_ID = re.compile(r'[A-Za-z0-9_-]{1,80}')
CSV_COLUMNS = ('drawing_id', 'device_id', 'session_id', 'label', 'stroke', 'hand', 'sample', 't_ms')
LEGACY_ENDPOINT_MS = 50
# Dígitos y signos de operación (la botonera los muestra como + − × ÷).
LABELS = frozenset('0123456789+-*/')
# En /entregas la plataforma oculta la cifra de cada evento label antes de dárselo a
# la ETL de los alumnos. El evento se mantiene porque marca el final del dibujo.
HIDDEN_LABEL = '?'


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (float, int, str)):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _sequence(value):
    number = _number(value)
    return int(number) if number is not None and number.is_integer() and number >= 0 else None


def _point(source, timestamp, coordinates):
    if not isinstance(source, dict) or timestamp is None:
        return None
    values = [_number(source.get(axis)) for axis in coordinates]
    if None in values:
        return None
    return dict(zip(('t', 'x', 'y', 'z'), (timestamp, *values)))


def _controller_point(controller, timestamp):
    return _point(controller, timestamp, ('tx', 'ty', 'tz'))


@dataclass
class _Stroke:
    hand: str
    key: str
    points: list = field(default_factory=list)

    def add(self, point):
        if point and (not self.points or point['t'] > self.points[-1]['t']):
            self.points.append(point)


@dataclass
class _Capture:
    device_id: str
    session_id: str
    active: dict = field(default_factory=dict)
    strokes: list = field(default_factory=list)
    previous: dict | None = None
    packet_sequences: set = field(default_factory=set)
    event_sequences: set = field(default_factory=set)
    stroke_count: int = 0

    def start(self, hand, event):
        self.previous = None
        self.stroke_count += 1
        event_sequence = _sequence(event.get('n'))
        key = str(event_sequence) if event_sequence is not None else f's{self.stroke_count}'
        stroke = _Stroke(hand, key)
        self.strokes.append(stroke)
        self.active[hand] = stroke
        return stroke

    def finish(self, hand, event, endpoint, stats):
        stroke = self.active.pop(hand, None)
        if stroke is None:
            return
        if event.get('lost'):
            self.strokes.remove(stroke)
            if not self.strokes:
                stats['unlabelled'] += 1
        else:
            stroke.add(endpoint)

    def label(self, label, drawings, stats):
        if self.strokes:
            strokes = [stroke for stroke in self.strokes if stroke.points]
            self.strokes.clear()
            self.active.clear()
            if not strokes:
                stats['unlabelled'] += 1
                return
            drawing = {
                'id': f'{self.device_id}:{self.session_id}:{strokes[0].key}',
                'device_id': self.device_id,
                'session_id': self.session_id,
                'label': label,
                'labels': [label],
                'strokes': [{'hand': stroke.hand, 'points': stroke.points} for stroke in strokes],
            }
            drawings.append(drawing)
            self.previous = drawing
        elif self.previous is not None:
            if self.previous['label'] == label:
                stats['duplicates'] += 1
            else:
                self.previous['label'] = label
                self.previous['labels'].append(label)
                stats['corrections'] += 1

    def clear(self, event, stats):
        if event.get('reason') == 'label':
            return
        self.previous = None
        had_strokes = bool(self.strokes)
        hand = event.get('hand')
        if event.get('reason') == 'button' and hand in HANDS:
            self.active.pop(hand, None)
            self.strokes = [stroke for stroke in self.strokes if stroke.hand != hand]
        else:
            self.active.clear()
            self.strokes.clear()
        if had_strokes and not self.strokes:
            stats['unlabelled'] += 1


def _endpoint(event, index, transitions, controllers, packet_time):
    event_time = _number(event.get('t'))
    timestamp = packet_time if event_time is None else event_time
    tip = _point(event.get('tip'), timestamp, ('x', 'y', 'z'))
    recent = timestamp is not None and packet_time is not None and abs(packet_time - timestamp) <= LEGACY_ENDPOINT_MS
    if tip is not None or not recent:
        return tip, recent

    # En los CSV anteriores, la posición del paquete sirve para el evento solo
    # cuando el estado final del mando corresponde a ese extremo del trazo.
    hand = event['hand']
    controller = controllers.get(hand)
    if (transitions.get(hand) == index and isinstance(controller, dict)
            and controller.get('ink') == (event['type'] == 'stroke_start')):
        return _controller_point(controller, timestamp), recent
    return None, recent


def _process_packet(capture, packet, drawings, stats):
    sequence = _sequence(packet.get('seq'))
    if sequence is not None:
        if sequence in capture.packet_sequences:
            return
        capture.packet_sequences.add(sequence)

    events = []
    transitions = {}
    for event in packet.get('events') or ():
        if not isinstance(event, dict):
            continue
        event_sequence = _sequence(event.get('n'))
        if event_sequence is not None:
            if event_sequence in capture.event_sequences:
                continue
            capture.event_sequences.add(event_sequence)
        hand = event.get('hand')
        if hand in HANDS and event.get('type') in ('stroke_start', 'stroke_end'):
            transitions[hand] = len(events)
        events.append(event)

    timestamp = _number(packet.get('t'))
    controllers = packet.get('controllers')
    if not isinstance(controllers, dict):
        controllers = {}
    sampled_starts = set()
    for index, event in enumerate(events):
        kind, hand = event.get('type'), event.get('hand')
        if kind in ('stroke_start', 'stroke_end') and hand in HANDS:
            point, recent = _endpoint(event, index, transitions, controllers, timestamp)
            if kind == 'stroke_start':
                capture.start(hand, event).add(point)
                sampled_starts.discard(hand)
                if point is not None and recent:
                    sampled_starts.add(hand)
            else:
                capture.finish(hand, event, point, stats)
        elif kind == 'label':
            raw_label = event.get('label')
            label = str(raw_label)
            if label in LABELS or label == HIDDEN_LABEL:
                # La app antigua emitía la etiqueta antes de cerrar la tinta
                # activa. Esos cierres, si están en el mismo paquete, le pertenecen.
                for following_index in range(index + 1, len(events)):
                    following = events[following_index]
                    following_hand = following.get('hand')
                    if (following.get('type') != 'stroke_end' or following_hand not in HANDS
                            or following_hand not in capture.active):
                        break
                    point, _ = _endpoint(following, following_index, transitions, controllers, timestamp)
                    capture.finish(following_hand, following, point, stats)
                capture.label(label, drawings, stats)
        elif kind == 'clear':
            capture.clear(event, stats)

    for hand, stroke in capture.active.items():
        controller = controllers.get(hand)
        if isinstance(controller, dict) and controller.get('ink') and hand not in sampled_starts:
            stroke.add(_controller_point(controller, timestamp))


def build_datasets(packets):
    """Construye un dibujo por intento etiquetado, con su secuencia de trazos."""
    drawings = []
    stats = {'duplicates': 0, 'corrections': 0, 'unlabelled': 0}
    captures = {}
    for packet in packets:
        device_id = packet['device_id']
        session_id = packet.get('session_id') or 'legacy'
        key = (device_id, session_id)
        if key not in captures:
            captures[key] = _Capture(device_id, session_id)
        _process_packet(captures[key], packet, drawings, stats)
    stats['unlabelled'] += sum(bool(capture.strokes) for capture in captures.values())
    return {'drawings': drawings, 'stats': stats}


def dataset_csv(result, kind):
    """Devuelve posiciones o desplazamientos en orden de dibujo, trazo y muestra."""
    coordinates = {
        'positions': ('x', 'y', 'z'),
        'displacements': ('dx', 'dy', 'dz'),
    }.get(kind)
    if coordinates is None:
        raise ValueError('Tipo de dataset desconocido.')

    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow((*CSV_COLUMNS, *coordinates))
    for drawing in result['drawings']:
        strokes = drawing['strokes']
        origin = min(stroke['points'][0]['t'] for stroke in strokes)
        for stroke_index, stroke in enumerate(strokes):
            previous = None
            for sample_index, point in enumerate(stroke['points']):
                if kind == 'positions' or previous is not None:
                    metadata = [drawing['id'], drawing['device_id'], drawing['session_id'], drawing['label'],
                                stroke_index, stroke['hand'], sample_index, round(point['t'] - origin, 6)]
                    values = [point[axis] for axis in ('x', 'y', 'z')]
                    if kind == 'displacements':
                        values = [round(value - previous[axis], 10) for axis, value in zip(('x', 'y', 'z'), values)]
                    writer.writerow((*metadata, *values))
                previous = point
    return output.getvalue()


def _arrival(row):
    timestamp = _number(row.get('server_time'))
    if timestamp is not None:
        return timestamp
    if row.get('iso_time'):
        try:
            date = datetime.fromisoformat(row['iso_time'])
            return date.replace(tzinfo=date.tzinfo or timezone.utc).timestamp()
        except (ValueError, OverflowError, OSError):
            pass
    return None


def _recorded_packet(row, name, line):
    device = (row.get('device_id') or '').strip().upper()
    session = (row.get('session_id') or '').strip()
    time = _number(row.get('t_device'))
    sequence = _sequence(row.get('seq'))
    if not DEVICE_ID.fullmatch(device) or (session and not SESSION_ID.fullmatch(session)):
        raise ValueError(f'{name}, fila {line}: identificador de gafa o sesión no válido.')
    if time is None or sequence is None:
        raise ValueError(f'{name}, fila {line}: faltan la secuencia o el tiempo de la gafa.')
    try:
        events = json.loads(row.get('events') or '[]')
        if not isinstance(events, list):
            raise ValueError
    except ValueError:
        raise ValueError(f'{name}, fila {line}: la columna events debe contener un array JSON.') from None

    controllers = {}
    for hand in HANDS:
        values = [_number(row.get(f'{hand}_tip_{axis}')) for axis in ('x', 'y', 'z')]
        if None not in values:
            controllers[hand] = dict(zip(('tx', 'ty', 'tz'), values))
            controllers[hand]['ink'] = (row.get(f'{hand}_ink') or '').strip().lower() in ('1', 'true')

    return {'device_id': device, 'session_id': session, 'seq': sequence, 't': time,
            'controllers': controllers, 'events': events, 'server_time': _arrival(row)}


def read_recordings(files):
    """Lee las partes CSV de la grabadora, incluidas las anteriores al ID de sesión."""
    if not isinstance(files, list) or not files or any(
        not isinstance(file, dict) or not isinstance(file.get('text'), str) for file in files
    ):
        raise ValueError('Selecciona uno o más archivos CSV de la grabadora.')

    packets = []
    for file in sorted(files, key=lambda item: str(item.get('name') or '')):
        name = str(file.get('name') or 'CSV')
        reader = csv.DictReader(io.StringIO(file['text'].lstrip('\ufeff'), newline=''), strict=True)
        try:
            if not {'device_id', 'seq', 't_device', 'events'}.issubset(reader.fieldnames or []):
                raise ValueError(f'{name}: faltan las columnas del CSV de telemetría.')
            for row in reader:
                packets.append(_recorded_packet(row, name, reader.line_num))
        except csv.Error as error:
            raise ValueError(f'{name}, fila {reader.line_num}: CSV no válido.') from error

    # El mismo paquete grabado por dos portátiles comparte la hora del servidor.
    # La hora de recepción en el navegador y el nombre de la parte sirven de respaldo.
    packets.sort(key=lambda packet: (packet['server_time'] is None, packet['server_time'] or 0))
    legacy_sessions = {}
    known_packets = {}
    for packet in packets:
        if packet['session_id']:
            continue
        device, sequence, time = packet['device_id'], packet['seq'], packet['t']
        identity = (device, sequence, time)
        if identity in known_packets:
            packet['session_id'] = known_packets[identity]
            continue
        number, last_sequence, last_time = legacy_sessions.get(device, (1, -1, -1))
        if sequence <= last_sequence and (sequence == 1 or time < last_time):
            number += 1
        packet['session_id'] = f'legacy-{number}'
        legacy_sessions[device] = number, sequence, time
        known_packets[identity] = packet['session_id']

    return packets
