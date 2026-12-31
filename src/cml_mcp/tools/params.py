# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions
# are met:
# 1. Redistributions of source code must retain the above copyright
#    notice, this list of conditions and the following disclaimer.
# 2. Redistributions in binary form must reproduce the above copyright
#    notice, this list of conditions and the following disclaimer in the
#    documentation and/or other materials provided with the distribution.

# THIS SOFTWARE IS PROVIDED BY THE AUTHOR AND CONTRIBUTORS ``AS IS'' AND
# ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED.  IN NO EVENT SHALL THE AUTHOR OR CONTRIBUTORS BE LIABLE
# FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
# DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS
# OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION)
# HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
# LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY
# OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF
# SUCH DAMAGE.

"""
Parameter types shared by several tools, with the descriptions clients see in the input schema.
"""

from typing import Annotated

from pydantic import Field

Confirm = Annotated[
    bool,
    Field(description="Leave false to preview the effect. Set true only after the user has explicitly confirmed this destructive action."),
]
WaitForConvergence = Annotated[
    bool,
    Field(
        description="If true, block until booting has finished and the state is stable, or wait_timeout runs out. If false, return at once."
    ),
]
DEFAULT_WAIT_TIMEOUT = 600
WaitTimeout = Annotated[
    int,
    Field(ge=1, le=3600, description="Seconds to wait when wait_for_convergence is true. Booting continues in CML if this runs out."),
]
Offset = Annotated[int, Field(ge=0, description="Number of results to skip. Use it with limit to get the next page.")]
