"""
crawler.py - Backward-compatible Facade Module.
Re-exports all functions from the modular `crawler_engine` package.
"""

from crawler_engine import (
    normalize_url_for_login,
    get_seed_credentials,
    solve_slider_puzzle,
    dismiss_role_dialogs,
    wait_for_rendering,
    close_popups,
    bypass_splash_screen,
    solve_graphic_captcha,
    wait_and_solve_altcha,
    download_apk_in_background,
    inspect_and_harvest_dialog_apks,
    harvest_and_dismiss_popups,
    phase_homepage_apk_hunt,
    perform_smooth_footer_journey,
    harvest_footer_legal_intelligence,
    ensure_terms_and_agreements_checked,
    switch_login_tab,
    switch_from_register_to_login,
    phase_1_authentication,
    check_and_handle_in_crawl_login,
    phase_2_context_exploration,
    phase_3_affiliate_profile,
    audit_form_before_submit,
    read_and_fix_validation_errors,
    wait_with_stuck_detection,
    phase_4_financial_execution,
    crawl_and_record
)

__all__ = [
    "normalize_url_for_login",
    "get_seed_credentials",
    "solve_slider_puzzle",
    "dismiss_role_dialogs",
    "wait_for_rendering",
    "close_popups",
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

if __name__ == "__main__":
    import sys
    import asyncio
    test_url = sys.argv[1] if len(sys.argv) > 1 else "https://www.cricway.online"
    asyncio.run(crawl_and_record(test_url, duration=60))
