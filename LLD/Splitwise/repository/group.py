from typing import Optional, Dict, List
from core.group import Group

class GroupRepository:

    def __init__(self):
        self.groups = {}
    
    def addGroup(self, group: Group):
        
        if group.id not in self.groups:
            self.groups[group.id] = group
    
    def getGroupById(self, group_id: int) -> Optional[Group]:

        if group_id in self.groups:
            return self.groups[group_id]
            
        return None
    
    # def getGroupsByIds(self, group_ids: List[int]) -> Dict[int, Optional[Group]]:

    #     groupMap = {}
    #     for group_id in group_ids:
    #         groupMap[group_id] = self.groups.get(group_id)
        
    #     return groupMap
