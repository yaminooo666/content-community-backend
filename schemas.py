from pydantic import BaseModel,ConfigDict,Field,EmailStr
from typing import Optional,Literal,List
from datetime import datetime


class CreateUser(BaseModel):
    name:str = Field(min_length=1)
    email: EmailStr = Field(max_length=120)
    password:str = Field(min_length=1)

class LoginUser(BaseModel):
    name:str
    password:str

class CreatePost(BaseModel):
    title:str
    content:str
    category_id:Optional[int]=None

class UserOut(BaseModel):
    id: int
    name: str
    
    model_config = ConfigDict(from_attributes=True)


class CategoryOut(BaseModel):
    id:int
    name:Optional[str]=None

    model_config = ConfigDict(from_attributes=True)


class PostOut(BaseModel):
    id:int
    title:str
    content:str

    created_at:datetime
    updated_at:datetime
    
    owner:UserOut
    category:Optional[CategoryOut]=None

    ai_summary:Optional[str]=None

    model_config = ConfigDict(from_attributes=True)


class PostOutWithVotes(BaseModel):
    post:PostOut
    votes:int

    model_config = ConfigDict(from_attributes=True)


class PostListOut(BaseModel):
    items: List[PostOutWithVotes]
    total: int
    limit: int
    skip: int


class UpdatePost(BaseModel):
    title:Optional[str]=None
    content:Optional[str]=None
    category_id:Optional[int]=None
    

class VoteCreate(BaseModel):
    dir:Literal[0,1]
    post_id:int


class CommentCreate(BaseModel):
    content:str

class CommentOut(BaseModel):
    id:int
    created_at:datetime
    content:str
    is_deleted:bool
    user:UserOut

    model_config = ConfigDict(from_attributes=True)

