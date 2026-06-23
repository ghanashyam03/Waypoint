import os

from personal_os.core.exceptions import ConfigurationError


def load_prompt_template(name: str, version: str) -> str:
    """Loads a prompt template from the filesystem by its name and version.

    For example, load_prompt_template("prioritization", "1") will search for
    a file named 'prioritization_v1.txt' in this directory and return its content.
    """
    base_dir = os.path.dirname(os.path.abspath(__file__))
    filename = f"{name}_v{version}.txt"
    filepath = os.path.join(base_dir, filename)

    if not os.path.exists(filepath):
        raise ConfigurationError(
            f"Prompt template '{filename}' not found. Expected path: {filepath}"
        )

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            return f.read()
    except Exception as e:
        raise ConfigurationError(
            f"Failed to read prompt template '{filename}' from {filepath}: {str(e)}"
        )
