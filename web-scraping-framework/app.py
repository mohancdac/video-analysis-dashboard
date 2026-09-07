import streamlit as st

from ui.components import inject_custom_css
from ui.external_jobs_workspace import render_external_jobs_workspace
from ui.osint_workspace import render_osint_workspace
from ui.virustotal_workspace import render_virustotal_workspace

# Page Configuration
st.set_page_config(
    page_title="Web Investigation Framework",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Inject modern dark theme styles
inject_custom_css()

pages = [
    st.Page(
        render_osint_workspace,
        title="Web Scraping",
        icon=":material/manage_search:",
        default=True,
    ),
    st.Page(
        render_virustotal_workspace,
        title="VirusTotal Dashboard",
        icon=":material/security:",
    ),
    st.Page(
        render_external_jobs_workspace,
        title="External job monitor",
        icon=":material/monitoring:",
    ),
]

navigation = st.navigation(pages, position="top")
navigation.run()
