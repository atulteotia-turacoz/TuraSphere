"""What a team member can be allowed to do, and which API needs which permission.

MODULES is what the role editor shows. ROUTES maps every logged-in endpoint
("module.function") to the permission it needs. A member calling an endpoint that
is not listed is refused, so a new endpoint starts closed for members until it is
added here (tests/test_team_access.py fails until it is).
"""
from typing import Dict, Iterable, List, Optional, Set

VIEW, CREATE, EDIT, DELETE = "view", "create", "edit", "delete"
CRUD = [VIEW, CREATE, EDIT, DELETE]

ACTION_LABELS = {
    "view": "View", "create": "Create", "edit": "Edit", "delete": "Delete",
    "export": "Export", "approve": "Approve / reject", "send": "Send emails", "host": "Host meetings",
    "accounts": "Manage doctor logins",
}

# `services`: the module is available only if the organisation has one of these.
# `data`: records belong to someone, so own / selected / all applies.
MODULES = [
    {"key": "kol_database", "label": "KOL Database", "actions": CRUD + ["export", "send", "accounts"],
     # Boards pick their doctors here and Find New KOLs moves them here.
     "services": ["assessments", "assessment_forms", "advisory_boards", "find_kols"], "data": True, "record_label": "doctors"},
    {"key": "conferences", "label": "Conference Calendar", "actions": CRUD,
     "services": ["assessments", "assessment_forms", "advisory_boards", "find_kols"], "data": True,
     "record_label": "conferences"},
    {"key": "assessments", "label": "KOL Assessment", "actions": CRUD + ["approve", "export"],
     "services": ["assessments"], "data": True, "record_label": "HCPs"},
    {"key": "assessment_forms", "label": "KOL Assessment Forms", "actions": CRUD,
     "services": ["assessment_forms"], "data": True, "record_label": "form links"},
    {"key": "find_kols", "label": "Find New KOLs", "actions": CRUD + ["approve", "export"],
     "services": ["find_kols"], "data": True, "record_label": "KOLs"},
    {"key": "advisory_boards", "label": "Advisory Boards", "actions": CRUD + ["send", "host"],
     "services": ["advisory_boards"], "data": True, "record_label": "boards"},
    {"key": "surveys", "label": "Surveys", "actions": CRUD,
     "services": ["surveys"], "data": True, "record_label": "surveys"},
    {"key": "polling", "label": "Polling & Live Polls", "actions": CRUD + ["export"],
     "services": ["polling"], "data": True, "record_label": "polls"},
    {"key": "publications", "label": "Publications", "actions": [VIEW], "services": ["publications"], "data": False},
    {"key": "consensus", "label": "Consensus", "actions": [VIEW], "services": ["consensus"], "data": False},
    {"key": "recent_guidelines", "label": "Guidelines", "actions": [VIEW],
     "services": ["recent_guidelines"], "data": False},
    {"key": "settings", "label": "Organisation settings", "actions": [VIEW, EDIT], "services": None, "data": False,
     "hint": "SMTP, meeting platforms, search keys, parameters, categories, email logs"},
    {"key": "billing", "label": "Plan & billing", "actions": [VIEW, EDIT], "services": None, "data": False},
]
DATA_MODULES = [m["key"] for m in MODULES if m["data"]]


def modules_for(services: Iterable[str]) -> List[dict]:
    """The modules an organisation can hand out, given what it is entitled to."""
    have = set(services)
    return [m for m in MODULES if m["services"] is None or have & set(m["services"])]


def clean_permissions(perms: Optional[Iterable[str]], services: Iterable[str]) -> List[str]:
    """Keep the permissions that exist and that the organisation has, in catalog
    order. Any action on a module implies seeing it."""
    wanted = set(perms or [])
    out = []
    for m in modules_for(services):
        got = [f"{m['key']}.{a}" for a in m["actions"] if f"{m['key']}.{a}" in wanted]
        if got and got[0] != f"{m['key']}.view":
            got.insert(0, f"{m['key']}.view")
        out += got
    return out


# Permission -> endpoints. "a|b" means either is enough; "*" is any team member:
# lookups that several modules' forms need, with nothing private in them.
_RULES: Dict[str, str] = {
    "*": """
        kol_tiers.list_tiers assessment_parameters.user_list_parameters master_data.list_my_categories
        account_config.get_config_status advisory_services.list_advisory_services
        advisory_services.get_advisory_service meeting_provider.list_configured_providers
        meeting_provider.get_active_provider_config dr_communications.email_types kol_directory.export_columns
    """,
    # KOL Database
    "kol_database.view": """
        dr_communications.list_contacts dr_communications.list_communications dr_communications.list_templates
        dr_communications.email_log dr_communications.get_communication dr_communications.list_failed
        dr_projects.list_projects
    """,
    "kol_database.create": """
        dr_communications.create_contact dr_communications.import_contacts dr_communications.create_template
    """,
    "kol_database.edit": """
        dr_communications.update_contact dr_communications.log_communication dr_communications.update_template
        dr_projects.create_project dr_projects.update_project
    """,
    "kol_database.create|kol_database.edit|kol_database.send": """
        dr_communications.upload_attachment dr_communications.preview
    """,
    "kol_database.delete": """
        dr_communications.delete_contact dr_communications.delete_communication dr_communications.delete_template
        dr_projects.delete_project
    """,
    "kol_database.export": "dr_communications.export_contacts dr_communications.export_email_log",
    "kol_database.send": "dr_communications.send dr_communications.resend",
    "kol_database.accounts": "dr_accounts.get_account dr_accounts.create_account dr_accounts.update_account",
    # Conference Calendar (notifying doctors is kol_database.send)
    "conferences.view": "conferences.list_conferences",
    "conferences.create": "conferences.create_conference",
    "conferences.edit": "conferences.update_conference",
    "conferences.delete": "conferences.delete_conference",
    # KOL Assessment
    "assessments.view": """
        hcp.list_hcps hcp.get_hcp hcp.download_consent hcp.download_cv
        assessment.get_parameter_scores assessment.assessment_stats assessment.get_assessment
        assessment.list_assessments assessment.get_audit_trail
    """,
    "assessments.create": "hcp.create_hcp form_links.start_assessment_from_submission",
    "assessments.create|assessments.edit": """
        hcp.extract_cv_fields hcp.parse_rows hcp.check_duplicate hcp.upload_cv hcp.upload_consent
        assessment.score_manual assessment.score_automated assessment.score_with_ai
    """,
    "assessments.edit": "hcp.update_hcp assessment.override_parameter_score",
    "assessments.delete": "hcp.delete_hcp",
    "assessments.approve": """
        assessment.verify_parameter_score assessment.reject_assessment assessment.approve_assessment
    """,
    "assessments.export": "assessment.download_assessment_pdf assessment.export_assessment_csv",
    # KOL Assessment Forms
    "assessment_forms.view": """
        form_links.list_form_links form_links.list_submissions form_links.download_submission_cv
    """,
    "assessment_forms.create": "form_links.create_form_link",
    "assessment_forms.edit": "form_links.toggle_form_link",
    "assessment_forms.edit|assessments.create": "form_links.mark_submission_assessed",
    "assessment_forms.delete": "form_links.delete_form_link form_links.delete_submission",
    # Find New KOLs
    "find_kols.view": """
        kol_directory.list_kols kol_directory.kol_facets kol_directory.directory_insights kol_directory.get_kol
        kol_directory.experience_missing kol_scrape.ctri_captcha kol_scrape.list_pending kol_scrape.pending_facets
        ctri.list_harvests ctri.ctri_stats ctri.list_investigators
    """,
    "find_kols.create": """
        kol_directory.create_kol kol_directory.bulk_create_kols kol_directory.add_hcp_to_directory
        kol_scrape.scrape kol_scrape.submit_for_approval ctri.start_harvest ctri.send_for_verification
    """,
    "find_kols.edit": """
        kol_directory.move_to_database kol_directory.update_kol kol_directory.enrich_kol kol_directory.update_kol_from_ctri
        kol_directory.update_kols_from_ctri kol_directory.enrich_kols_bulk kol_directory.experience_fetch
        kol_scrape.enrich_pending kol_scrape.find_pending_own_page kol_scrape.find_pending_own_pages
        kol_scrape.find_pending_contacts ctri.match_directory
    """,
    "find_kols.approve": "kol_scrape.approve_pending kol_scrape.reject_pending kol_scrape.approve_bulk",
    "find_kols.export": "kol_directory.export_kols",
    "find_kols.delete": """
        kol_directory.delete_kols_bulk kol_directory.delete_kol
        kol_scrape.delete_pending_bulk kol_scrape.delete_pending
    """,
    # Surveys, polls
    "surveys.view": "surveys.list_surveys surveys.get_survey surveys.get_survey_results",
    "surveys.create": "surveys.create_survey",
    "surveys.edit": "surveys.update_survey",
    "surveys.delete": "surveys.delete_survey surveys.delete_response",
    "surveys.create|surveys.edit|polling.create|polling.edit": "surveys.upload_survey_image",
    "polling.view": "polls.list_polls polls.get_poll polls.get_poll_results",
    "polling.create": "polls.create_poll",
    "polling.edit": "polls.update_poll",
    "polling.delete": "polls.delete_poll polls.delete_vote",
    "polling.export": "polls.download_poll_pptx",
    # Advisory boards. Work inside a board (agenda, participants, documents,
    # minutes, team, clients) is "edit"; removing something with content is "delete".
    "advisory_boards.view": """
        advisory_boards.list_advisory_boards advisory_boards.get_advisory_board board_kols.list_board_kols
        board_sections.list_board_sections board_sections.list_meeting_sections
        meetings.list_board_meetings meetings.get_primary_meeting meetings.list_all_meetings meetings.get_meeting
        meetings.list_meeting_chat meetings.list_agenda_items meetings.list_participants
        meeting_documents.list_meeting_documents meeting_documents.download_meeting_document
        meeting_documents.preview_meeting_document meeting_documents.list_document_comments
        meeting_transcripts.get_meeting_recording meeting_transcripts.stream_meeting_recording
        meeting_transcripts.create_recording_play_link meeting_transcripts.get_meeting_transcript
        meeting_transcripts.download_recording_transcript meeting_transcripts.get_recording_transcript
        meeting_engagements.list_meeting_surveys meeting_engagements.list_meeting_polls
        meeting_engagements.list_pending_pre_meeting_surveys meeting_engagements.get_meeting_engagement
        meeting_engagements.get_meeting_discussion meeting_minutes.get_minutes meeting_minutes.list_minutes_comments
        manuscripts.list_manuscripts manuscripts.get_manuscript
        meeting_livekit.livekit_participants meeting_livekit.live_transcript meeting_livekit.livekit_recording_status
        board_clients.list_board_clients board_clients.list_board_approvals board_status.get_board_status
        board_workspace.list_board_team board_workspace.list_board_activity board_emails.list_board_emails
    """,
    "advisory_boards.create": """
        advisory_boards.create_advisory_board meetings.create_meeting
    """,
    "advisory_boards.edit": """
        advisory_boards.update_advisory_board
        board_sections.create_board_section board_sections.update_board_section board_sections.delete_board_section
        board_sections.create_meeting_section board_sections.delete_meeting_section
        meetings.provision_meeting_link meetings.update_meeting meetings.add_agenda_item meetings.update_agenda_item
        meetings.delete_agenda_item meetings.invite_participants meetings.update_participant
        meetings.regenerate_participant_token meetings.remove_participant
        meeting_documents.upload_meeting_document meeting_documents.update_meeting_document
        meeting_documents.create_document_share_link meeting_documents.revoke_document_share_link
        meeting_documents.set_document_visibility meeting_documents.add_document_comment
        meeting_documents.delete_document_comment
        meeting_transcripts.upload_meeting_recording meeting_transcripts.generate_transcript_from_recording
        meeting_transcripts.create_meeting_transcript meeting_transcripts.edit_meeting_transcript
        meeting_transcripts.finalize_meeting_transcript meeting_transcripts.sync_recording_from_zoom
        meeting_engagements.link_meeting_survey meeting_engagements.unlink_meeting_survey
        meeting_engagements.link_meeting_poll meeting_engagements.unlink_meeting_poll
        meeting_engagements.add_meeting_comment meeting_engagements.delete_meeting_comment
        meeting_engagements.add_meeting_session_comment meeting_engagements.delete_meeting_session_comment
        meeting_minutes.create_minutes meeting_minutes.edit_minutes meeting_minutes.finalize_minutes
        meeting_minutes.add_minutes_comment meeting_minutes.delete_minutes_comment
        manuscripts.create_manuscript manuscripts.update_manuscript manuscripts.transition_manuscript_status
        manuscripts.add_manuscript_comment manuscripts.delete_manuscript_comment
        board_clients.create_board_client board_clients.set_client_password board_clients.update_board_client
        board_clients.regenerate_client_token board_clients.delete_board_client
        board_workspace.assign_board_team_member board_workspace.update_board_team_member
        board_workspace.remove_board_team_member
    """,
    "advisory_boards.delete": """
        advisory_boards.delete_advisory_board meetings.delete_meeting
        meeting_documents.delete_meeting_document meeting_transcripts.delete_meeting_recording
        manuscripts.delete_manuscript
    """,
    "advisory_boards.send": """
        meetings.resend_participant_invite meeting_minutes.share_minutes board_clients.send_client_invite
        board_emails.send_board_email
    """,
    "advisory_boards.host": """
        meetings.get_meeting_sdk_signature meetings.send_meeting_chat meetings.set_meeting_chat_enabled
        meetings.start_meeting meetings.end_meeting meetings.reopen_meeting
        meeting_livekit.get_livekit_token meeting_livekit.livekit_mute meeting_livekit.livekit_remove
        meeting_livekit.live_transcript_start meeting_livekit.live_transcript_stop
        meeting_livekit.livekit_recording_start meeting_livekit.livekit_recording_stop
    """,
    # Settings, billing
    "settings.view": """
        search_integrations.account_ws_get search_integrations.account_ws_usage search_integrations.account_gs_get
        twitter_config.account_get account_config.get_account_smtp account_config.list_account_providers
        account_config.list_account_email_logs
    """,
    "settings.edit": """
        search_integrations.account_ws_put search_integrations.account_ws_delete search_integrations.account_ws_test
        search_integrations.account_gs_put search_integrations.account_gs_delete search_integrations.account_gs_test
        twitter_config.account_upsert twitter_config.account_delete twitter_config.account_test
        account_config.upsert_account_smtp account_config.delete_account_smtp account_config.send_test_email
        account_config.test_account_livekit account_config.upsert_account_provider
        account_config.delete_account_provider
        assessment_parameters.user_update_parameters assessment_parameters.user_create_custom_parameter
        assessment_parameters.user_update_custom_parameter assessment_parameters.user_delete_custom_parameter
        master_data.create_my_category master_data.update_my_category master_data.toggle_my_category
        master_data.delete_my_category
    """,
    "billing.view": """
        subscription.get_billing subscription.get_subscription subscription.list_invoices
        subscription.download_invoice_pdf
    """,
    "billing.edit": """
        subscription.update_billing subscription.subscribe subscription.create_razorpay_order
        subscription.verify_payment_and_subscribe subscription.cancel_subscription
    """,
}
ROUTES: Dict[str, List[str]] = {
    name: perm.split("|") for perm, names in _RULES.items() for name in names.split()
}


def endpoint_name(endpoint) -> str:
    return f"{endpoint.__module__.rsplit('.', 1)[-1]}.{endpoint.__name__}"


def allowed(endpoint, perms: Set[str]) -> bool:
    need = ROUTES.get(endpoint_name(endpoint)) if endpoint else None
    return bool(need) and ("*" in need or any(p in perms for p in need))


def denial(endpoint) -> str:
    """"You don't have permission to delete in Surveys. Ask your organisation admin." """
    need = (ROUTES.get(endpoint_name(endpoint)) if endpoint else None) or []
    if need and need[0] != "*":
        module, action = need[0].split(".")
        label = next(m["label"] for m in MODULES if m["key"] == module)
        return f"You don't have the \"{ACTION_LABELS[action]}\" permission for {label}. Ask your organisation admin."
    return "This is available only to your organisation admin."
