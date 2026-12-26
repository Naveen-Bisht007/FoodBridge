from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, model_validator



class DonationCreate(BaseModel):
    donor_id: int = Field(gt=0)

    food_name: str = Field(min_length=2, max_length=100)

    category: Literal[
        "cooked_food",
        "packaged_food",
        "fruits_vegetables",
        "other"
    ]

    quantity_meals: int = Field(gt=0, le=10000)

    dietary_type: Literal[
        "vegetarian",
        "non_vegetarian",
        "vegan"
    ]

    prepared_at: datetime
    best_before: datetime
    pickup_deadline: datetime

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)

    @model_validator(mode="after")
    def validate_timeline(self):
        timestamps = [
            self.prepared_at,
            self.best_before,
            self.pickup_deadline
        ]
        
        if any(t.utcoffset() is None for t in timestamps):
            raise ValueError(
                "All timestamps must include a timezone offset"
            )
        
        if self.pickup_deadline <= datetime.now(timezone.utc):
            raise ValueError(
                "pickup_deadline must be in the future"
            )

        if self.best_before <= self.prepared_at:
            raise ValueError(
                "best_before must be after prepared_at"
            )

        if not self.prepared_at < self.pickup_deadline <= self.best_before:
            raise ValueError(
                "pickup_deadline must be after prepared_at "
                "and no later than best_before"
            )

        return self
class ReservationCreate(BaseModel):
    ngo_id: int = Field(gt=0)

class AcceptanceCreate(BaseModel):
    ngo_id: int = Field(gt=0)

class PickupAssignmentCreate(BaseModel):
    ngo_id: int = Field(gt=0)
    volunteer_id: int = Field(gt=0)

class PickupCollectionCreate(BaseModel):
    volunteer_id: int = Field(gt=0)

class PickupDeliveryCreate(BaseModel):
    volunteer_id: int = Field(gt=0)