import csv
import io
import json
import unittest

from datasets import build_datasets, dataset_csv, read_recordings


def event(kind, n, timestamp, hand='right', **fields):
    return {'type': kind, 'n': n, 't': timestamp, 'hand': hand, **fields}


def tip(x):
    return {'x': x, 'y': x * 2, 'z': -x}


def packet(seq, *events, time=None, x=None, ink=False, hand='right', session='session'):
    controllers = {}
    if x is not None:
        controllers[hand] = {'tx': x, 'ty': x * 2, 'tz': -x, 'ink': ink}
    return {'device_id': 'Q01', 'session_id': session, 'seq': seq, 't': time if time is not None else seq * 10,
            'controllers': controllers, 'events': list(events)}


def raw_file(name, rows, with_session=False):
    output = io.StringIO()
    columns = ['server_time', 'device_id', 'seq', 't_device', 'right_tip_x', 'right_tip_y', 'right_tip_z',
               'right_ink', 'events']
    if with_session:
        columns.append('session_id')
    writer = csv.writer(output)
    writer.writerow(columns)
    for server_time, sample in rows:
        controller = sample['controllers'].get('right', {})
        row = [server_time, sample['device_id'], sample['seq'], sample['t'], controller.get('tx'),
               controller.get('ty'), controller.get('tz'), int(controller.get('ink', False)), json.dumps(sample['events'])]
        if with_session:
            row.append(sample['session_id'])
        writer.writerow(row)
    return {'name': name, 'text': output.getvalue()}


class DatasetTests(unittest.TestCase):
    def test_operation_symbols_are_labels_and_other_keys_are_ignored(self):
        packets = []
        for index, label in enumerate(['+', '-', '*', '/', 'x', '10']):
            seq, n = index * 3, index * 4
            packets += [
                packet(seq + 1, event('stroke_start', n + 1, seq * 10 + 10, tip=tip(0)), x=0, ink=True),
                packet(seq + 2, event('stroke_end', n + 2, seq * 10 + 20, tip=tip(1)), x=1),
                packet(seq + 3, event('label', n + 3, seq * 10 + 30, label=label),
                       event('clear', n + 4, seq * 10 + 30, reason='label')),
            ]
        result = build_datasets(packets)
        self.assertEqual([drawing['label'] for drawing in result['drawings']], ['+', '-', '*', '/'])
        positions = list(csv.DictReader(io.StringIO(dataset_csv(result, 'positions'))))
        self.assertEqual([row['label'] for row in positions][::2], ['+', '-', '*', '/'])

    def test_two_strokes_share_label_without_a_displacement_between_them(self):
        packets = [
            packet(1, event('stroke_start', 1, 10, tip=tip(0)), x=0, ink=True),
            packet(2, x=1, ink=True),
            packet(3, event('stroke_end', 2, 30, tip=tip(2)), x=2),
            packet(4, x=123),
            packet(5, event('stroke_start', 3, 50, 'left', tip=tip(10))),
            packet(6, event('stroke_end', 4, 60, 'left', tip=tip(12))),
            packet(7, event('label', 5, 70, label='4'), event('clear', 6, 70, reason='label')),
        ]
        result = build_datasets(packets)
        drawing, = result['drawings']
        self.assertEqual(drawing['labels'], ['4'])
        self.assertEqual([[point['x'] for point in stroke['points']] for stroke in drawing['strokes']],
                         [[0, 1, 2], [10, 12]])
        positions = list(csv.DictReader(io.StringIO(dataset_csv(result, 'positions'))))
        self.assertEqual([float(row['t_ms']) for row in positions], [0, 10, 20, 40, 50])
        self.assertEqual({row['drawing_id'] for row in positions}, {drawing['id']})
        self.assertEqual({row['label'] for row in positions}, {'4'})
        delta = list(csv.DictReader(io.StringIO(dataset_csv(result, 'displacements'))))
        self.assertEqual([(row['stroke'], row['hand'], row['sample']) for row in delta],
                         [('0', 'right', '1'), ('0', 'right', '2'), ('1', 'left', '1')])
        self.assertEqual([(float(row['dx']), float(row['dy']), float(row['dz'])) for row in delta],
                         [(1, 2, -1), (1, 2, -1), (2, 4, -2)])

    def test_replayed_labels_are_idempotent_and_a_new_stroke_starts_a_new_drawing(self):
        first = packet(3, event('label', 3, 30, label='2'))
        corrected = packet(6, event('label', 5, 60, label='3'))
        packets = [
            packet(1, event('stroke_start', 1, 10, tip=tip(0))),
            packet(2, event('stroke_end', 2, 20, tip=tip(1))),
            first, first,
            packet(4, first['events'][0]),
            packet(5, event('label', 4, 50, label='2')),
            corrected, packet(7, corrected['events'][0]),
            packet(8, event('stroke_start', 6, 80, tip=tip(0))),
            packet(9, event('stroke_end', 7, 90, tip=tip(2))),
            packet(10, event('label', 8, 100, label='3')),
        ]
        result = build_datasets(packets)
        self.assertEqual(result['stats'], {'duplicates': 1, 'corrections': 1, 'unlabelled': 0})
        self.assertEqual([drawing['labels'] for drawing in result['drawings']], [['2', '3'], ['3']])
        self.assertEqual(len({drawing['id'] for drawing in result['drawings']}), 2)

    def test_legacy_label_can_precede_an_implicit_end(self):
        packets = [
            packet(1, event('stroke_start', 1, 10), x=0, ink=True),
            packet(2, x=1, ink=True),
            packet(3, event('label', 2, 29, label='8'), event('stroke_end', 3, 30),
                   event('clear', 4, 30, reason='label'), x=2),
            packet(4, x=10, ink=True),
        ]
        drawing, = build_datasets(packets)['drawings']
        self.assertEqual([point['x'] for point in drawing['strokes'][0]['points']], [0, 1, 2])

    def test_clear_and_tracking_loss_do_not_label_abandoned_ink(self):
        packets = [
            packet(1, event('stroke_start', 1, 10, 'left', tip=tip(0))),
            packet(2, event('stroke_end', 2, 20, 'left', tip=tip(1))),
            packet(3, event('stroke_start', 3, 30, tip=tip(5))),
            packet(4, event('stroke_end', 4, 40, tip=tip(6)), event('clear', 5, 40, reason='button')),
            packet(5, event('label', 6, 50, label='1')),
            packet(6, event('clear', 7, 60, reason='keyboard')),
            packet(7, event('label', 8, 70, label='2')),
            packet(8, event('stroke_start', 9, 80, tip=tip(2))),
            packet(9, event('stroke_end', 10, 90, lost=True)),
            packet(10, event('label', 11, 100, label='3')),
            packet(11, event('stroke_start', 12, 110, tip=tip(4))),
        ]
        result = build_datasets(packets)
        drawing, = result['drawings']
        self.assertEqual(drawing['labels'], ['1'])
        self.assertEqual([stroke['hand'] for stroke in drawing['strokes']], ['left'])
        self.assertEqual(result['stats'], {'duplicates': 0, 'corrections': 0, 'unlabelled': 2})

    def test_legacy_parts_can_be_loaded_out_of_order_with_overlaps_and_resets(self):
        first = packet(1, event('stroke_start', 1, 10), x=0, ink=True)
        second = packet(2, event('stroke_end', 2, 20), x=2)
        third = packet(3, event('label', 3, 30, label='6'))
        first_part = raw_file('z_parte001.csv', [(100, first), (101, second)])
        second_part = raw_file('x_parte002.csv', [(101, second), (102, third)])
        new_session = raw_file('a_parte001.csv', [
            (103, packet(1, event('stroke_start', 1, 12), time=12, x=5, ink=True)),
            (104, packet(2, event('stroke_end', 2, 23), time=23, x=6)),
            (105, packet(3, event('label', 3, 34, label='9'), time=34)),
        ])
        result = build_datasets(read_recordings([new_session, second_part, first_part, second_part]))
        self.assertEqual([(drawing['session_id'], drawing['label']) for drawing in result['drawings']],
                         [('legacy-1', '6'), ('legacy-2', '9')])

    def test_explicit_sessions_isolate_concurrent_traces_for_the_same_device(self):
        rows = [
            (100, packet(1, event('stroke_start', 1, 10, tip=tip(0)), session='one')),
            (101, packet(1, event('stroke_start', 1, 10, tip=tip(10)), session='two')),
            (102, packet(2, event('stroke_end', 2, 20, tip=tip(1)), session='one')),
            (103, packet(2, event('stroke_end', 2, 20, tip=tip(11)), session='two')),
            (104, packet(3, event('label', 3, 30, label='1'), session='one')),
            (105, packet(3, event('label', 3, 30, label='2'), session='two')),
        ]
        result = build_datasets(read_recordings([raw_file('recording.csv', rows, with_session=True)]))
        self.assertEqual([(drawing['session_id'], drawing['label']) for drawing in result['drawings']],
                         [('one', '1'), ('two', '2')])
        self.assertEqual([[point['x'] for point in drawing['strokes'][0]['points']] for drawing in result['drawings']],
                         [[0, 1], [10, 11]])

    def test_invalid_csv_reports_filename(self):
        with self.assertRaisesRegex(ValueError, 'wrong.csv'):
            read_recordings([{'name': 'wrong.csv', 'text': 'other,columns\n1,2\n'}])


if __name__ == '__main__':
    unittest.main()
