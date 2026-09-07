"""Policy: the rules that decide things, as pure functions.

These are the parts worth arguing about — who may delete a run, which discovered
reference is worth spending API budget on, whether an account is over its rate cap.
They live here rather than inside SQL or a Streamlit callback so they can be read in one
place and unit tested exhaustively.
"""
