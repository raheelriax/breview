"""What the app can ask for. Each group of requests has its own file."""
from pathlib import Path

from agents import workspace
from api.adding import Adding
from api.answers import Answers
from api.chats import Chats
from api.connections import Connections
from api.desk import Desk
from api.drafts import Drafts
from api.elsewhere import Elsewhere
from api.home import Home
from api.options import Options
from api.overview import Overview
from api.pictures import Pictures
from api.pulls import Pulls
from api.questions import Questions
from api.repos import Repos
from api.reviews import Reviews
from api.standing import Standing
from api.updates import Updates
from config import settings
from notes.store import Store


class Service:
    def __init__(self, store: Store, cache: Path, config: Path = settings.CONFIG, folder: str = "", asked: str = ""):
        self.store, self.repos = store, Repos(config, folder, asked)
        self.workspaces = workspace.Workspaces(cache)
        self.answers = Answers(store, self.repos)
        self.pictures = Pictures(store, cache)
        self.updates = Updates(store, cache, config)
        self.desk = Desk()
        self.home = Home(store, self.repos)
        self.standing = Standing(self.repos)
        self.elsewhere = Elsewhere(store, self.repos)
        self.overview = Overview(store, self.repos)
        self.connections = Connections(self.repos)
        self.chats = Chats(store, cache, self.repos, self.workspaces, self.answers, self.elsewhere)
        self.questions = Questions(store, cache, self.repos, self.workspaces, self.answers, self.elsewhere, self.chats)
        self.pulls = Pulls(store, cache, self.repos, self.workspaces, self.answers, self.standing)
        self.drafts = Drafts(store, cache, self.repos, self.answers, self.chats, self.pulls, self.overview)
        self.reviews = Reviews(store, cache, self.repos, self.workspaces, self.answers, self.chats, self.drafts)
        self.options = Options(cache, self.repos, self.answers, self.pulls)
        self.adding = Adding(cache, self.repos, self.options)
