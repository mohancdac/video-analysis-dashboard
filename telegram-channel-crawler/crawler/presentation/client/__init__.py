"""Serialising what the API returns, in one place.

**What is left of a larger idea.** This package used to offer two interchangeable backends --
in process for Streamlit, over HTTP for the API -- so a view could be pointed at either and
the difference measured while the React console was being written. That comparison is what
proved the API covered what the UI needed; with Streamlit retired there is one caller and one
transport, so `Client`, `LocalClient`, `HttpClient` and `for_run` went with it.

`wire` stayed because the API routes use it: it is where a row becomes JSON, and that is a
rule about the response shape rather than scaffolding for a port that has finished.
"""
