from pydantic import BaseModel


class Preference(BaseModel):
    enabled: bool
