#!/usr/bin/env python3
"""Deprecated alias for :mod:`vcf_merger`; kept for backward compatibility."""

import warnings

from vcf_merger import *  # noqa: F401,F403
from vcf_merger import VCFMerger, main  # noqa: F401

warnings.warn(
    "'merge_script' is deprecated; import from 'vcf_merger' instead.",
    DeprecationWarning,
    stacklevel=2,
)

if __name__ == "__main__":
    main()
