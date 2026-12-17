import fakes
from conftest import Browser

PDF_ONLY = {'documentOnly': True}


def ready_with_madmp(alice: Browser, world: fakes.World) -> dict:
    first = alice.review()
    assert first['status'] == 'generating'
    world.documents[-1]['state'] = 'DoneDocumentState'
    return alice.review(generatedUuid=first['generatedUuid'])


def upload(alice: Browser, **extra: object) -> dict:
    return alice.run(alice.approve(alice.review(**extra), **extra))


def test_document_with_generated_madmp(alice, world):
    world.lose_create_response = False
    review = ready_with_madmp(alice, world)

    assert [f['filename'] for f in review['files']] == [
        'My-DMP.pdf',
        'Ocean-Study-maDMP.json',
    ]
    assert review['metadata']['creators'] == [{'name': 'Doe, alice'}]
    assert (
        review['metadata']['description'] == '<p>Waves &amp; &lt;tides&gt;</p>'
    )
    assert world.creations == 0

    attempt = alice.approve(review)
    assert world.creations == 0
    done = alice.run(attempt)

    assert done['state'] == 'done', done['error']
    assert sorted(world.depositions['101']['files']) == [
        'My-DMP.pdf',
        'Ocean-Study-maDMP.json',
    ]
    assert world.created_documents == 1


def test_history_generates_nothing(alice, world):
    url = f'/projects/{fakes.PROJECT}/submissions'

    assert alice.get(url).json() == []
    assert world.created_documents == 0


def test_madmp_of_another_revision_is_not_paired(alice, world):
    world.documents.append(
        fakes.document(
            '00000000-0000-0000-0000-000000000009',
            fakes.MADMP,
            event='older-event',
        ),
    )

    assert alice.review()['status'] == 'generating'
    assert world.created_documents == 1


def test_without_generation_permission(alice, world):
    world.may_generate = False

    review = alice.review()

    assert review['status'] == 'blocked'
    assert review['canSendDocumentOnly']
    assert alice.review(**PDF_ONLY)['status'] == 'ready'


def test_selected_madmp_goes_once_on_its_own(alice, world):
    world.documents = [
        fakes.document('00000000-0000-0000-0000-000000000001', fakes.MADMP),
    ]
    world.settings['eligibleDocuments'] = [
        {'templateUuid': fakes.MADMP[0], 'formatUuid': fakes.MADMP[1]},
    ]

    files = alice.review()['files']

    assert [f['role'] for f in files] == ['madmp']


def test_not_eligible(alice, world):
    world.settings['eligibleDocuments'] = []

    assert alice.review()['status'] == 'blocked'


def test_changed_review_needs_new_approval(alice, world):
    review = alice.review(**PDF_ONLY)
    world.settings['visibility'] = 'restricted'
    body = alice.request(fingerprint=review['fingerprint'], **PDF_ONLY)

    answer = alice.post('/submissions', body).json()

    assert answer['review']['metadata']['access_right'] == 'restricted'
    assert world.creations == 0


def test_lost_response_does_not_create_a_second_draft(alice, world):
    world.lose_create_response = True

    failed = upload(alice, **PDF_ONLY)
    assert failed['error']
    again = alice.review(**PDF_ONLY)
    assert again['status'] == 'unfinished'
    done = alice.run(again['submission'] | {'error': None})

    assert done['state'] == 'done', done['error']
    assert world.creations == 1


def test_repeated_click_returns_the_same_attempt(alice, world):
    review = alice.review(**PDF_ONLY)

    first = alice.approve(review, **PDF_ONLY)
    second = alice.approve(review, **PDF_ONLY)

    assert first['id'] == second['id']


def test_failed_file_is_reported_and_resumed(alice, world):
    review = ready_with_madmp(alice, world)
    world.fail_upload = 'Ocean-Study-maDMP.json'

    failed = alice.run(alice.approve(review))

    assert [f['status'] for f in failed['files']] == ['uploaded', 'pending']
    world.fail_upload = None
    assert alice.run(failed | {'error': None})['state'] == 'done'


def test_discard_removes_the_new_draft(alice, world):
    world.fail_upload = 'My-DMP.pdf'
    failed = upload(alice, **PDF_ONLY)

    answer = alice.post(f'/submissions/{failed["id"]}/discard').json()

    assert answer['draftRemoved'] is True
    assert world.depositions == {}


def test_update_keeps_edits_made_in_zenodo(alice, world):
    done = upload(alice, **PDF_ONLY)
    world.depositions['101']['metadata']['title'] = 'Edited in Zenodo'
    world.depositions['101']['files']['extra.txt'] = b'added by hand'
    world.settings['visibility'] = 'restricted'
    extra = {'targetId': done['id'], **PDF_ONLY}

    review = alice.review(**extra)

    assert review['action'] == 'update'
    assert review['changes'] == []
    assert review['metadataNote']
    assert review['keptFiles'] == ['extra.txt']
    assert review['files'][0]['action'] == 'replace'
    assert alice.run(alice.approve(review, **extra))['state'] == 'done'
    assert world.depositions['101']['metadata']['title'] == 'Edited in Zenodo'
    assert world.creations == 1


def test_update_changes_untouched_metadata(alice, world):
    done = upload(alice, **PDF_ONLY)
    world.settings['visibility'] = 'restricted'
    extra = {'targetId': done['id'], **PDF_ONLY}

    review = alice.review(**extra)

    assert review['changes'] == [
        {'field': 'access_right', 'current': 'open', 'proposed': 'restricted'},
    ]
    assert alice.run(alice.approve(review, **extra))['state'] == 'done'
    metadata = world.depositions['101']['metadata']
    assert metadata['access_right'] == 'restricted'
    assert metadata['keywords']


def test_file_changed_in_zenodo_is_not_overwritten(alice, world):
    done = upload(alice, **PDF_ONLY)
    world.depositions['101']['files']['My-DMP.pdf'] = b'edited'

    review = alice.review(targetId=done['id'], **PDF_ONLY)

    assert review['status'] == 'blocked'
    assert world.depositions['101']['files']['My-DMP.pdf'] == b'edited'


def test_published_record_gets_a_new_version(alice, world):
    done = upload(alice, **PDF_ONLY)
    world.depositions['101']['submitted'] = True
    extra = {'targetId': done['id'], **PDF_ONLY}

    review = alice.review(**extra)
    assert review['action'] == 'newVersion'
    result = alice.run(alice.approve(review, **extra))

    assert result['state'] == 'done', result['error']
    assert result['draftUrl'].endswith('/601')


def test_deleted_draft_offers_a_fresh_start(alice, world):
    done = upload(alice, **PDF_ONLY)
    world.depositions.clear()

    review = alice.review(targetId=done['id'], **PDF_ONLY)

    assert review['canStartFresh']
    checked = alice.post(f'/submissions/{done["id"]}/check').json()
    assert checked['remoteState'] == 'deleted'


def test_history_is_shared_by_download_permission(alice, bob, world):
    done = upload(alice, **PDF_ONLY)
    url = f'/projects/{fakes.PROJECT}/submissions'

    assert [item['id'] for item in bob.get(url).json()] == [done['id']]
    checked = bob.post(f'/submissions/{done["id"]}/check').json()
    assert checked['remoteState'] == 'unverified'
    assert bob.post(f'/submissions/{done["id"]}/advance').status_code == 403

    world.no_access.add('bob')
    assert bob.get(url).status_code == 403
    assert bob.post(f'/submissions/{done["id"]}/check').status_code == 403


def test_failed_community_selection_keeps_the_draft(alice, world):
    world.settings['community'] = {'id': 'c', 'slug': 'ocean', 'title': 'Ocean'}
    world.community_fails = True

    done = upload(alice, **PDF_ONLY)

    assert done['state'] == 'done', done['error']
    assert done['communityStatus'] == 'failed'


def test_sign_in_cannot_be_completed_by_another_user(alice, bob):
    state = alice.post('/connections/sandbox/start').json()['state']

    answer = bob.post('/connections/complete', {'state': state, 'code': 'c'})

    assert answer.status_code == 400


def test_foreign_origin_and_instance_are_refused(client, alice):
    alice.headers['Origin'] = 'https://evil.example.com'
    assert alice.post('/connections/sandbox/start').status_code == 403

    alice.headers['X-Dsw-Api-Url'] = 'https://evil.example.com/api'
    assert alice.get('/connections').status_code == 401


def test_new_version_applies_approved_metadata(alice, world):
    done = upload(alice, **PDF_ONLY)
    world.depositions['101']['submitted'] = True
    world.settings['visibility'] = 'restricted'
    extra = {'targetId': done['id'], **PDF_ONLY}

    result = alice.run(alice.approve(alice.review(**extra), **extra))

    assert not result['metadataSkipped']
    assert world.depositions['601']['metadata']['access_right'] == 'restricted'


def test_metadata_edited_after_approval_is_reported(alice, world):
    done = upload(alice, **PDF_ONLY)
    world.settings['visibility'] = 'restricted'
    extra = {'targetId': done['id'], **PDF_ONLY}
    attempt = alice.approve(alice.review(**extra), **extra)
    world.depositions['101']['metadata']['title'] = 'Edited meanwhile'

    result = alice.run(attempt)

    assert result['state'] == 'done'
    assert result['metadataSkipped']
    assert world.depositions['101']['metadata']['access_right'] == 'open'


def test_ineligible_document_is_refused_before_anything_else(bob, world):
    # Not connected, and still being generated: neither matters.
    world.settings['eligibleDocuments'] = []
    world.documents[0]['state'] = 'QueuedDocumentState'

    review = bob.review()

    assert review['status'] == 'blocked'
    assert 'cannot be submitted' in review['reason']
    assert world.created_documents == 0


def test_settings_of_a_single_workspace_wizard(alice, world):
    world.single_workspace = True
    world.settings['visibility'] = 'restricted'

    review = alice.review(**PDF_ONLY)

    assert review['status'] == 'ready'
    assert review['metadata']['access_right'] == 'restricted'


def test_madmp_in_another_format_is_refused(alice, world):
    world.settings['madmpTemplates'][0]['formatUuid'] = fakes.PDF[1]
    world.documents.append(
        fakes.document(
            '00000000-0000-0000-0000-000000000009',
            (fakes.MADMP[0], fakes.PDF[1]),
        ),
    )

    review = alice.review()

    assert review['status'] == 'blocked'
    assert 'not a JSON file' in review['reason']
    assert review['canSendDocumentOnly']


def test_madmp_that_does_not_parse_is_not_uploaded(alice, world):
    review = ready_with_madmp(alice, world)
    world.contents[world.documents[-1]['uuid']] = b'%PDF-1.7'

    failed = alice.run(alice.approve(review))

    assert 'not a JSON file' in failed['error']
    assert world.creations == 0


def test_document_submitted_in_another_tab_is_not_sent_again(alice, world):
    first_tab = alice.review(**PDF_ONLY)
    second_tab = alice.review(**PDF_ONLY)
    done = alice.run(alice.approve(first_tab, **PDF_ONLY))

    body = alice.request(fingerprint=second_tab['fingerprint'], **PDF_ONLY)
    answer = alice.post('/submissions', body).json()

    assert answer['review']['status'] == 'submitted'
    assert [s['id'] for s in answer['review']['submissions']] == [done['id']]
    assert world.creations == 1
    separate = alice.review(separate=True, **PDF_ONLY)
    assert separate['status'] == 'ready'


def test_discard_keeps_a_draft_with_files_added_in_zenodo(alice, world):
    world.fail_upload = 'My-DMP.pdf'
    failed = upload(alice, **PDF_ONLY)
    world.depositions['101']['files']['data.csv'] = b'added by hand'
    url = f'/submissions/{failed["id"]}/discard'

    preview = alice.get(url).json()
    answer = alice.post(url).json()

    assert preview['draft'] == 'keep'
    assert preview['otherFiles'] == ['data.csv']
    assert answer['draftRemoved'] is False
    assert answer['draftUrl'].endswith('/101')
    assert world.depositions['101']['files'] == {'data.csv': b'added by hand'}


def test_discard_keeps_a_draft_whose_file_was_replaced(alice, world):
    review = ready_with_madmp(alice, world)
    world.fail_upload = 'Ocean-Study-maDMP.json'
    failed = alice.run(alice.approve(review))
    world.depositions['101']['files']['My-DMP.pdf'] = b'replaced by hand'

    answer = alice.post(f'/submissions/{failed["id"]}/discard').json()

    assert answer['draft'] == 'keep'
    assert answer['otherFiles'] == ['My-DMP.pdf']
    assert '101' in world.depositions


def test_discard_preview_changes_nothing(alice, world):
    world.fail_upload = 'My-DMP.pdf'
    failed = upload(alice, **PDF_ONLY)

    preview = alice.get(f'/submissions/{failed["id"]}/discard').json()

    assert preview['draft'] == 'delete'
    assert preview['otherFiles'] == []
    assert '101' in world.depositions
    assert alice.review(**PDF_ONLY)['status'] == 'unfinished'
