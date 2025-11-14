from pydantic import BaseModel
from fastapi_users import schemas
import uuid
from typing import Optional, List
from datetime import date
import numpy as np
from collections import defaultdict
from typing import List, Dict, Any


class UserRead(schemas.BaseUser[uuid.UUID]):
    name: str
    surname: str
    birthday: Optional[date] = None


class UserCreate(schemas.BaseUserCreate):
    name: str
    surname: str
    birthday: Optional[date] = None


class UserUpdate(schemas.BaseUserUpdate):
    name: Optional[str] = None
    surname: Optional[str] = None
    birthday: Optional[date] = None

class TrainResponse(BaseModel):
    message: str
    is_trained: bool
    user_id: str
    X: List[Any]  
    params: Dict[str, Any]
    mapped_baseline_assignments: List[Any]
    mapped_del_eff_assignments_on_full: List[Any]
    gold_assignments_on_full: List[Any]
    alignment_score: float
    changed_points: List[Any]