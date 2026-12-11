from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.rearrangements import SlipForm, adopt, issue, latest, lookup

router = APIRouter(prefix="/scenes", tags=["Rearrangement slips"])


@router.post("/{code}/rearrangements", status_code=201)
def request_slip(code: str, form: SlipForm, user=Depends(allow("operator"))):
    """Ask for a slip on the current rejected layout; repeated requests return it."""
    with transaction() as conn:
        return issue(conn, code, form, user["username"])


@router.get("/{code}/rearrangements")
def scene_slips(code: str, _user=Depends(allow())):
    """Latest slip for this lesson (``null`` when none was ever requested)."""
    with transaction() as conn:
        return latest(conn, code)


@router.get("/{code}/rearrangements/{slip_id}")
def view_slip(code: str, slip_id: int, _user=Depends(allow())):
    """Read a slip; the stage layout and rejection record are left untouched."""
    with transaction() as conn:
        return lookup(conn, code, slip_id)


@router.post("/{code}/rearrangements/{slip_id}/adopt", status_code=201)
def adopt_slip(code: str, slip_id: int, user=Depends(allow("operator"))):
    """Put a slip's layout on stage exactly once; retrying returns the same turn."""
    with transaction() as conn:
        return adopt(conn, code, slip_id, user["username"])
