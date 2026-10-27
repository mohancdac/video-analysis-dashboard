from crawler_engine.credentials import (
    clean_url_to_homepage,
    normalize_url_for_login,
    get_seed_credentials
)
from crawler_engine.solvers import (
    solve_slider_puzzle,
    dismiss_role_dialogs,
    wait_for_rendering,
    close_popups,
    bypass_splash_screen,
    solve_graphic_captcha,
    wait_and_solve_altcha,
    dismiss_cookie_and_consent_banners
)
from crawler_engine.apk_hunter import (
    download_apk_in_background,
    inspect_and_harvest_dialog_apks,
    harvest_and_dismiss_popups,
    phase_homepage_apk_hunt
)
from crawler_engine.legal_harvester import (
    perform_smooth_footer_journey,
    harvest_footer_legal_intelligence
)
from crawler_engine.auth import (
    ensure_terms_and_agreements_checked,
    switch_login_tab,
    switch_from_register_to_login,
    phase_1_authentication,
    check_and_handle_in_crawl_login
)
from crawler_engine.cashier import (
    phase_2_context_exploration,
    phase_3_affiliate_profile,
    audit_form_before_submit,
    read_and_fix_validation_errors,
    wait_with_stuck_detection,
    phase_4_financial_execution
)
from crawler_engine.runner import crawl_and_record

__all__ = [
    "clean_url_to_homepage",
    "normalize_url_for_login",
    "get_seed_credentials",
    "solve_slider_puzzle",
    "dismiss_role_dialogs",
    "wait_for_rendering",
    "close_popups",
    "dismiss_cookie_and_consent_banners",
    "bypass_splash_screen",
    "solve_graphic_captcha",
    "wait_and_solve_altcha",
    "download_apk_in_background",
    "inspect_and_harvest_dialog_apks",
    "harvest_and_dismiss_popups",
    "phase_homepage_apk_hunt",
    "perform_smooth_footer_journey",
    "harvest_footer_legal_intelligence",
    "ensure_terms_and_agreements_checked",
    "switch_login_tab",
    "switch_from_register_to_login",
    "phase_1_authentication",
    "check_and_handle_in_crawl_login",
    "phase_2_context_exploration",
    "phase_3_affiliate_profile",
    "audit_form_before_submit",
    "read_and_fix_validation_errors",
    "wait_with_stuck_detection",
    "phase_4_financial_execution",
    "crawl_and_record"
]
