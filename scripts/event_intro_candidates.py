#!/usr/bin/env python3
"""Build a read-only event intro review queue from official manifests and archive evidence."""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import time
from collections import Counter
from pathlib import Path

import event_transitions as archive
import sync

OUTPUT = archive.CACHE / 'intro-discovery'
INSPECTIONS = archive.CACHE / 'intro-inspections'
SCHEMA = 1

NEXT_STEP = {
    'candidate-needs-recovery': 'Recover exact source, then verify clip, dependencies and browser playback.',
    'recovered-needs-review': 'Identify the event entrance, convert and visually review.',
    'needs-inspection': 'Inspect the exact bundle for candidate clips.',
    'inspection-failed': 'Investigate the decoder errors and retry.',
    'unavailable': 'Check the original CDN URL, checksum or archived source.',
    'unknown': 'Find an archived manifest or verify the activity bundle mapping.',
}
ARCHIVE_STATUS = {'recovered': 'recovered-needs-review', 'source-recovered': 'recovered-needs-review',
                  'no-candidate-clip': 'no-named-candidate'}


def current_source(client):
    asset_base, version, manifest = sync.client_list(client)
    url = f'{asset_base.rstrip("/")}/{sync.PLATFORM}/assets/{version}/hot_update_list.json'
    source = {'server': client.server, 'resVersion': version, 'assetBase': asset_base, 'manifestUrl': url}
    if manifest.get('versionId') != version:
        raise ValueError(f'{url}: expected {version}, got {manifest.get("versionId")}')
    return source, manifest


def asset_key(path):
    parts = Path(path).parts
    return tuple(parts[1:4])  # events/<server>/<activity>/<bundle MD5 prefix>/asset.json


def plan_key(plan):
    info, source = plan['info'], plan['source']
    return source['server'], archive.activity_id(info['name']), info['md5'][:12]


def inspect(plan):
    """Read name evidence only. Exact bundle bytes are verified by the recovery downloader."""
    try:
        _, bundle, _ = archive.download(plan)
        env = archive.l2d._patch_unitypy().load(bundle)
        results, errors = [], []
        for obj in env.objects:
            if obj.type.name == 'AnimationClip':
                try:
                    results.append(archive.animation_info(obj, obj.read_typetree()))
                except Exception as error:
                    errors.append({'clipId': str(obj.path_id), 'error': str(error)})
        candidates = sorted({clip['name'] for clip in results if clip['candidate']})
        status = 'candidate-needs-recovery' if candidates else 'inspection-failed' if errors else 'no-named-candidate'
        return {'status': status, 'candidates': candidates, 'decodeErrors': errors}
    except Exception as error:
        return {'status': 'unavailable', 'error': str(error)}


def inspection_path(plan):
    return INSPECTIONS / f'{SCHEMA}-{plan["info"]["md5"]}.json'


def pinned_plans(sources):
    if not sources:
        return [], [], False
    path = INSPECTIONS / 'pinned-plans.json'
    key = archive.digest(json.dumps(sources, sort_keys=True).encode())
    if path.exists():
        saved = archive.read_json(path)
        if saved['sources'] == key and saved['schemaVersion'] == SCHEMA:
            return saved['plans'], [], True
    plans, errors = archive.discover(sources, all_versions=True)
    if not errors:
        archive.write_json(path, {'schemaVersion': SCHEMA, 'sources': key, 'plans': plans})
    return plans, errors, False


def observed_plans(current_plans):
    # Keep events whose physical bundle leaves the latest client between reports.
    path = INSPECTIONS / 'observed-plans.json'
    previous = archive.read_json(path)['plans'] if path.exists() else []
    by_version = {(plan_key(plan), plan['info']['md5']): plan for plan in [*previous, *current_plans]}
    if current_plans:
        archive.write_json(path, {'schemaVersion': SCHEMA, 'plans': list(by_version.values())})
    return by_version


def inventory(plans, current, coverage, recovered, players, review, catalogue, enabled=()):
    rows = {}
    for entry in coverage:
        server, activity, md5 = (entry[key] for key in ('server', 'activityId', 'md5'))
        status = ARCHIVE_STATUS.get(entry['status'], entry['status'])
        details = {key: entry[key] for key in ('asset', 'bundle', 'candidates', 'decodeErrors', 'source', 'error') if key in entry}
        rows[server, activity, md5[:12]] = {'md5': md5, 'status': status, **details}
    for entry in recovered:
        key = asset_key(entry['asset'])
        rows.setdefault(key, {}).update(status='recovered-needs-review', asset=entry['asset'],
                                        candidates=entry['candidates'])

    for plan in plans:
        key = plan_key(plan)
        row = rows.setdefault(key, {'status': 'needs-inspection'})
        info, source = plan['info'], plan['source']
        if row.get('md5', info['md5']) != info['md5']:
            raise ValueError(f'Activity bundle MD5 prefix collision: {key}')
        row.update(md5=info['md5'], bundle=info['name'], source=source, current=key in current,
                   downloadUrl=archive.l2d.download_url(source['assetBase'], sync.PLATFORM, source['resVersion'], info['name']))

    for pack in players:
        if pack.get('reviewed'):
            record = rows.setdefault(asset_key(pack['source']), {})
            record.update(status='enabled' if pack['folder'] in enabled else 'reviewed',
                          player=pack['folder'], reviewedClip=pack['clip'])
    for pack in review['packs']:
        if pack.get('status') == 'unsupported':
            record = rows.setdefault(asset_key(pack['source']), {})
            record.update(status='unsupported', reason=pack.get('reason') or pack.get('reviewNote'))
    notes = {activity: entry['reason'] for entry in review['deferred'] for activity in entry['activityId'].split('/')}
    observed = {(server, activity) for server, activity, _ in rows}
    for server, region in catalogue.items():
        for activity in region['activities']:
            if (server, activity) not in observed:
                rows[server, activity, ''] = {'status': 'unknown'}

    for (server, activity, md5_prefix), row in rows.items():
        metadata = catalogue.get(server, {}).get('activities', {}).get(activity, {})
        row.update(server=server, activityId=activity, md5Prefix=md5_prefix)
        for key in ('name', 'type', 'isReplicate', 'startTime'):
            if key in metadata:
                row[key] = metadata[key]
        if activity in notes:
            row.setdefault('reason', notes[activity])
    return rows


def fill_inspections(rows, plans, limit, only):
    pending = []
    now = int(time.time())
    for plan in plans:
        row = rows[plan_key(plan)]
        if row['status'] != 'needs-inspection':
            continue
        path = inspection_path(plan)
        old = archive.read_json(path) if path.exists() else None
        if old:
            row.update(old)
            failed = old['status'] in {'unavailable', 'inspection-failed'} or old.get('decodeErrors')
            if not failed or now - old.get('inspectedAt', 0) < 86_400:
                continue
        if not only or row['activityId'] in only:
            pending.append((old is not None, plan))
    # New bundles go ahead of retries, even when a failure was from the current client.
    pending.sort(key=lambda pair: (not pair[0], rows[plan_key(pair[1])].get('current', False),
                                   pair[1]['source']['resVersion'], plan_key(pair[1])), reverse=True)
    unique = {}
    for _, plan in pending:
        unique.setdefault(plan['info']['md5'], plan)
    selected = list(unique.values())[:limit]
    if not selected:
        return 0
    with concurrent.futures.ProcessPoolExecutor(min(3, len(selected))) as pool:
        results = dict(zip((plan['info']['md5'] for plan in selected), pool.map(inspect, selected)))
    for plan in selected:
        result = results[plan['info']['md5']]
        result['inspectedAt'] = now
        archive.write_json(inspection_path(plan), result)
    for _, plan in pending:
        if plan['info']['md5'] in results:
            rows[plan_key(plan)].update(results[plan['info']['md5']])
    return len(selected)


def summary(report):
    sections = ['# Event intro review queue',
                '', 'Evidence is for review. A candidate clip can belong to a shop, match or another UI.',
                '', '| Evidence | Regional bundle records |', '| --- | ---: |']
    sections.extend(f'| {status} | {count} |' for status, count in sorted(report['counts'].items()))
    if report['sourceErrors']:
        sections.extend(['', 'Some manifests could not be read. See the JSON report for errors.'])
    sections.extend(['', '## Next actions', '',
                     '| Region | Activity | Bundle MD5 prefix | Evidence | Next step |',
                     '| --- | --- | --- | --- | --- |'])
    for row in report['queue'][:50]:
        name = f'{row["activityId"]} · {row["name"]}' if row.get('name') else row['activityId']
        sections.append(f'| {row["server"]} | {name.replace("|", "&#124;")} | {row["md5Prefix"]} | {row["status"]} | {row["nextStep"]} |')
    if not report['appEnablementChecked']:
        sections.extend(['', 'This run did not compare the app enablement catalogue.'])
    sections.extend(['', 'The JSON artifact includes the full queue, explicit exceptions and exact source URLs.',
                     'Archive review and app enablement are separate. No packs or app configuration were changed.'])
    return '\n'.join(sections) + '\n'


def run(args):
    current_sources, current_plans, errors = [], [], []
    for client in sync.CLIENTS:
        try:
            source, manifest = current_source(client)
            current_sources.append(source)
            current_plans.extend(archive.activity_plans(source, manifest))
        except Exception as error:
            errors.append({'server': client.server, 'source': client.network_config_url, 'error': str(error)})

    pinned = archive.manifest_sources() if args.include_pinned else []
    historical, pinned_errors, pinned_cached = pinned_plans(pinned)
    observed = observed_plans(current_plans)
    plans = {(plan_key(plan), plan['info']['md5']): plan for plan in historical}
    plans.update(observed)
    plans = plans.values()
    load = lambda path: archive.read_json(archive.OUT / path)
    enabled = None if args.app_catalogue is None else {
        row['folder'].removeprefix('event-transitions/players/')
        for row in archive.read_json(args.app_catalogue)['entries']
    }
    rows = inventory(plans, {plan_key(plan) for plan in current_plans},
                     load('coverage.json')['bundles'], load('manifest.json')['assets'],
                     load('players/manifest.json')['packs'], load('player-review-plan.json'),
                     load('activity-catalogue.json')['regions'], enabled or ())
    inspected = fill_inspections(rows, plans, args.inspect_limit, set(args.only))
    records = sorted(rows.values(), key=lambda row: (row['server'], row['activityId'], row['md5Prefix']))
    queue = sorted((row for row in records if row['status'] in NEXT_STEP),
                   key=lambda row: (not row.get('current', False), list(NEXT_STEP).index(row['status']),
                                    -row.get('startTime', 0), row['activityId']))
    report = {
        'schemaVersion': SCHEMA, 'currentSources': current_sources, 'pinnedSourcesRequested': len(pinned),
        'pinnedSourcesRead': len(pinned) - len(pinned_errors), 'pinnedPlansFromCache': pinned_cached,
        'sourceErrors': errors + pinned_errors,
        'bundlesInspected': inspected, 'observedClientBundles': len(observed), 'appEnablementChecked': enabled is not None,
        'appEntriesWithoutReviewedPack': sorted((enabled or set()) - {row.get('player') for row in records if row['status'] == 'enabled'}),
        'counts': dict(Counter(row['status'] for row in records)), 'inventory': records,
        'queue': [{**row, 'nextStep': NEXT_STEP[row['status']]} for row in queue],
    }
    archive.write_json(args.output_dir / 'review-queue.json', report)
    (args.output_dir / 'summary.md').write_text(summary(report), 'utf-8')
    print(json.dumps(report['counts'], sort_keys=True), flush=True)
    return 0 if current_sources else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--include-pinned', action='store_true', help='also read the pinned historical manifests')
    parser.add_argument('--output-dir', type=Path, default=OUTPUT)
    parser.add_argument('--app-catalogue', type=Path, help='optional pinned app event-entrances.json for enablement comparison')
    parser.add_argument('--inspect-limit', type=int, default=0, help='maximum new exact bundle bytes to inspect')
    parser.add_argument('--only', action='append', default=[], metavar='ACTIVITY_ID', help='limit new clip inspection by ID')
    args = parser.parse_args()
    if args.inspect_limit < 0:
        parser.error('--inspect-limit must be zero or greater')
    raise SystemExit(run(args))


if __name__ == '__main__':
    main()
