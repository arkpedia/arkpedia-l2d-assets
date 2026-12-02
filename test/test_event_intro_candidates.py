import concurrent.futures
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import event_intro_candidates as queue
import event_transitions as archive


def plan(activity, md5, *, server='cn', version='26-11-27-released', suffix=''):
    source = {'server': server, 'resVersion': version, 'assetBase': 'https://example.test/assetbundle/official',
              'manifestUrl': f'https://example.test/manifest/{version}'}
    return {'info': {'name': f'activity/[uc]{activity}{suffix}.ab', 'md5': md5, 'abSize': 77}, 'source': source}


class EventIntroCandidatesTest(unittest.TestCase):
    def test_pinned_history_preserves_old_checksums_and_current_hashed_download(self):
        older = plan('act56side', '1' * 32, version='26-11-24-released')
        current = plan('act56side', '2' * 32, suffix='.44d806')
        plans = [older, current]
        by_version = {p['source']['resVersion']: {'abInfos': [p['info']]} for p in plans}
        with patch.object(archive, 'load_manifest', side_effect=lambda s: by_version[s['resVersion']]):
            latest, errors = archive.discover([p['source'] for p in plans])
            all_versions, _ = archive.discover([p['source'] for p in plans], all_versions=True)
        self.assertEqual(errors, [])
        self.assertEqual(latest, [current])
        self.assertCountEqual(all_versions, plans)
        self.assertEqual(archive.activity_id(current['info']['name']), 'act56side')
        self.assertTrue(archive.l2d.download_url(current['source']['assetBase'], 'Android',
                                                current['source']['resVersion'], current['info']['name'])
                        .endswith('/activity_%5Buc%5Dact56side.44d806.dat'))
        self.assertIsNone(archive.activity_id('activity/[uc]commonassets.44d806.ab'))
        self.assertIsNone(archive.activity_id('audio/custom_se/act56side.44d806.ab'))
        self.assertEqual(archive.logical_bundle_name('arts/ui/[uc]fxcommon.512bd6.ab'), 'arts/ui/[uc]fxcommon.ab')
        self.assertEqual(archive.logical_bundle_name('audio/custom_se/act56side.9884a9.ab'), 'audio/custom_se/act56side.ab')

    def test_enabled_reviewed_pending_unavailable_and_unknown_are_distinct(self):
        known = [plan(f'act{i}side', str(i) * 32) for i in range(1, 6)]
        recovered = [{'asset': f'events/cn/act{i}side/{str(i) * 12}/asset.json',
                      'candidates': [f'act{i}side_entry']} for i in range(1, 5)]
        players = [{'source': recovered[i - 1]['asset'], 'folder': f'cn/act{i}side/{str(i) * 12}',
                    'reviewed': True, 'clip': f'act{i}side_entry'} for i in (1, 2)]
        review = {'packs': [{'source': recovered[2]['asset'], 'status': 'unsupported', 'reason': 'known exception'}],
                  'deferred': [{'activityId': 'act4side/act4sre', 'reason': 'more review required'}]}
        coverage = [{'server': 'en', 'activityId': 'act5side', 'md5': '5' * 32, 'status': 'unavailable'}]
        catalogue = {'cn': {'activities': {'act7side': {'name': 'Only in activity table'}}}}
        result = queue.inventory(known, {queue.plan_key(known[-1])}, coverage, recovered, players,
                                 review, catalogue, enabled=[players[0]['folder']])
        self.assertEqual([result[queue.plan_key(p)]['status'] for p in known],
                         ['enabled', 'reviewed', 'unsupported', 'recovered-needs-review', 'needs-inspection'])
        self.assertEqual(result['cn', 'act3side', '3' * 12]['reason'], 'known exception')
        self.assertEqual(result['cn', 'act4side', '4' * 12]['reason'], 'more review required')
        self.assertEqual(result['en', 'act5side', '5' * 12]['status'], 'unavailable')
        self.assertEqual(result['cn', 'act7side', '']['status'], 'unknown')
        self.assertTrue(result[queue.plan_key(known[-1])]['current'])

    def test_exact_bundle_inspection_uses_original_animation_inventory(self):
        bundle = plan('act56side', '9' * 32, suffix='.44d806')
        def clip(path_id, name):
            return SimpleNamespace(path_id=path_id, type=SimpleNamespace(name='AnimationClip'),
                                   read_typetree=lambda: {'m_Name': name})
        objects = [clip(1, 'act56side_entry'), clip(2, 'act56side_idle'), clip(3, 'act56side_exit')]
        decoder = SimpleNamespace(load=lambda data: SimpleNamespace(objects=objects))
        with patch.object(archive, 'download', return_value=(b'zip', b'bundle', 'source')) as download, \
                patch.object(archive.l2d, '_patch_unitypy', return_value=decoder):
            result = queue.inspect(bundle)
        download.assert_called_once_with(bundle)
        self.assertEqual(result, {'status': 'candidate-needs-recovery', 'candidates': ['act56side_entry'], 'decodeErrors': []})
        with patch.object(archive, 'download', side_effect=ValueError('bad checksum')):
            self.assertEqual(queue.inspect(bundle), {'status': 'unavailable', 'error': 'bad checksum'})

    def test_observed_live_bundles_remain_after_rotation_and_pins_cache_only_metadata(self):
        older = plan('act42side', '3' * 32)
        current = plan('act56side', '9' * 32, suffix='.44d806')
        with tempfile.TemporaryDirectory() as temp, patch.object(queue, 'INSPECTIONS', Path(temp)):
            self.assertCountEqual(queue.observed_plans([older]).values(), [older])
            self.assertCountEqual(queue.observed_plans([current]).values(), [older, current])
            with patch.object(archive, 'discover', return_value=([older], [])) as discover:
                self.assertEqual(queue.pinned_plans([older['source']]), ([older], [], False))
                self.assertEqual(queue.pinned_plans([older['source']]), ([older], [], True))
                discover.assert_called_once_with([older['source']], all_versions=True)

    def test_new_bundle_is_not_starved_by_a_failed_retry(self):
        old = plan('act56side', '9' * 32, suffix='.44d806')
        pending = plan('act41side', '1' * 32, version='25-01-01-released')
        plans = [old, pending]
        rows = {queue.plan_key(p): {'status': 'needs-inspection', 'activityId': archive.activity_id(p['info']['name'])}
                for p in plans}
        rows[queue.plan_key(old)]['current'] = True
        with tempfile.TemporaryDirectory() as temp, patch.object(queue, 'INSPECTIONS', Path(temp)):
            archive.write_json(queue.inspection_path(old), {'status': 'unavailable', 'inspectedAt': 1})
            with patch.object(queue, 'inspect', return_value={'status': 'no-named-candidate'}) as inspect, \
                    patch.object(queue.concurrent.futures, 'ProcessPoolExecutor', concurrent.futures.ThreadPoolExecutor):
                self.assertEqual(queue.fill_inspections(rows, plans, 1, set()), 1)
                inspect.assert_called_once_with(pending)
        self.assertEqual(rows[queue.plan_key(old)]['status'], 'unavailable')
        self.assertEqual(rows[queue.plan_key(pending)]['status'], 'no-named-candidate')

    def test_queue_writes_reports_without_mutating_the_archive(self):
        wanted = plan('act56side', '9' * 32, suffix='.44d806')
        manifest = {'versionId': wanted['source']['resVersion'], 'abInfos': [wanted['info']]}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            out = root / 'archive'
            files = {'coverage.json': {'bundles': []}, 'manifest.json': {'assets': []},
                     'players/manifest.json': {'packs': []}, 'player-review-plan.json': {'packs': [], 'deferred': []},
                     'activity-catalogue.json': {'regions': {}}}
            for path, data in files.items():
                archive.write_json(out / path, data)
            before = {path: (out / path).read_bytes() for path in files}
            args = SimpleNamespace(include_pinned=False, inspect_limit=0, only=[], app_catalogue=None,
                                   output_dir=root / 'output')
            with patch.object(archive, 'OUT', out), patch.object(queue, 'INSPECTIONS', root / 'cache'), \
                    patch.object(queue.sync, 'CLIENTS', [object()]), \
                    patch.object(queue, 'current_source', return_value=(wanted['source'], manifest)):
                self.assertEqual(queue.run(args), 0)
            report = json.loads((args.output_dir / 'review-queue.json').read_text())
            self.assertEqual(report['counts'], {'needs-inspection': 1})
            self.assertEqual(report['queue'][0]['bundle'], 'activity/[uc]act56side.44d806.ab')
            self.assertIn('Inspect the exact bundle', (args.output_dir / 'summary.md').read_text())
            self.assertEqual({path: (out / path).read_bytes() for path in files}, before)


if __name__ == '__main__':
    unittest.main()
