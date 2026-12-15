"""B0: the original in-memory TCB-Tree, wrapped so the benchmark can call it.

Source: A. Brahmia et al., "Hybrid tree-based indexing for efficient data retrieval in
Smart Grids," Computers and Electrical Engineering, vol. 131, 2026.
Code: https://github.com/abdelbacet-brahmia/TCB-Tree (TCB-Tree.ipynb)

Only the wrapper class TCBOriginal at the bottom was written by our group. Everything
between the two marker lines is copied unchanged from the authors' notebook. B0 uses the
authors' own settings from the notebook: n = 0 (keep all groups), chunk_size = whole dataset, k = 3.
B0 handles one meter only, so it is run on AEP, HECPR and LCA, not on the scaled datasets.
"""

import time
import sys

# Same fix as in the notebook (marked FIX (our team)): the authors' tree is very deep and their
# search/size functions are recursive, so Python's default limit of 1000 is too small.
sys.setrecursionlimit(100000)

import pandas as pd
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

CONSUMPTION_COLUMN = "kwh"
TIME_COLUMN = "ts"

CONSUMPTION_RANGES = []
range_dict = {}

root = None
p = None

axisNode = 0
axisData = 0
comparison = 0

# ---------------- START: functions copied unchanged from TCB-Tree.ipynb ----------------
# 1. K-means consumption ranges
def scale_consumption_data(df):
    # Reshape CONSUMPTION_COLUMN data
    X = df[CONSUMPTION_COLUMN].values.reshape(-1, 1)

    # Scale the data
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    return X_scaled, scaler

def calc_consumption_ranges(df, X_scaled, k=3):
    df['cluster'] = KMeans(n_clusters=k, random_state=42).fit_predict(X_scaled)
    consumption_ranges = df.groupby('cluster')[CONSUMPTION_COLUMN].agg(['min', 'max']).sort_values('min').values.tolist()
    consumption_ranges[0][0], consumption_ranges[-1][1] = 0, float('inf')
    unique_consumption_levels = [0] + [r[1] for r in consumption_ranges[:-1]]
    return consumption_ranges, unique_consumption_levels

# 2. Tree Node classes
class TreeNode():
    def __init__(self):
            self.left = None
            self.right = None
            self.key = None

class LeafNode():
    def __init__(self):
            # super().__init__()
            self.left = None
            self.right = None
            self.key = None
            self.data = []
            self.level = None
            self.timeRange = None

# 3. Vertical groups functions
def get_range_index(consumption):
    for i, (start, end) in range_dict.items():
        if start <= consumption <= end:
            return i

def group_consumption_ranges(df, CONSUMPTION_RANGES):

    for i, (start, end) in enumerate(CONSUMPTION_RANGES):
        range_dict[i] = (start, end)


    df['range_index'] = df[CONSUMPTION_COLUMN].apply(get_range_index)

    groups = []
    current_group = []
    prev_index = None
    for index, row in df.iterrows():
        if prev_index is None:
            current_group.append((row[CONSUMPTION_COLUMN], row[TIME_COLUMN]))
        elif row['range_index'] == prev_index:
            current_group.append((row[CONSUMPTION_COLUMN], row[TIME_COLUMN]))
        else:
            groups.append(current_group)
            current_group = [(row[CONSUMPTION_COLUMN], row[TIME_COLUMN])]
        prev_index = row['range_index']

    if current_group:
        groups.append(current_group)

    return groups

def filter_groups_by_length(groups, n):
  filtered_groups = [group for group in groups if len(group) >= n]
  return filtered_groups

def merge_groups_within_ranges(filtered_groups, consumption_ranges, get_range_index):
    merged_groups = []

    if not filtered_groups:
        return merged_groups
    
    merged_groups.append(filtered_groups[0])  # Initialize merged_groups with the first group

    for group in filtered_groups[1:]:  # Iterate through the rest of the filtered_groups
        current_range_index = get_range_index(group[0][0])  # Get the consumption range index for the current group
        last_merged_range_index = get_range_index(merged_groups[-1][-1][0])  # Get the consumption range index for the last group in merged_groups

        if current_range_index == last_merged_range_index:  # If the current group and the last group in merged_groups have the same range index
            merged_groups[-1].extend(group)  # Merge the current group with the last group in merged_groups

        else:
            merged_groups.append(group)  # Append the current group to merged_groups
            
    return merged_groups

def process_data_in_chunks(dataframe, chunk_size, consumption_ranges, n, get_range_index):
    final_result_data_groups = []
    number_of_data_inserted = 0
    
    # Traverse the data in chunks of the given chunk_size
    for i in range(0, len(dataframe), chunk_size):
        # Process the current chunk
        df_chunk = dataframe[i:i + chunk_size]
        
        # Group the data based on consumption ranges
        result_groups = group_consumption_ranges(df_chunk, consumption_ranges)
        
        # Filter groups by their length
        result_filtered_groups = filter_groups_by_length(result_groups, n)
        
        # Merge groups within the consumption ranges
        result_merged_groups = merge_groups_within_ranges(result_filtered_groups, consumption_ranges, get_range_index)
        
        # Append each merged group to the final result and count the data points
        for group in result_merged_groups:
            final_result_data_groups.append(group)
            number_of_data_inserted += len(group)
    
    return final_result_data_groups, number_of_data_inserted

# 4. Tree construction functions (Insert)
def Insert (c,pt,father):
  global p,root
  if not c:
    print("empty")
  else:
    if p is None :
      p = LeafNode()
      p.data=c
      p.timeRange=[c[0][1],c[len(c)-1][1]]
      p.key=c[0][1]
      p.level=level(c)

    else:
      if pt.level > level(c) :
        if pt.right is None:
          pt.right = LeafNode()
          pt.right.timeRange=[c[0][1],c[len(c)-1][1]]
          pt.right.key=c[0][1]
          pt.right.data=c
          pt.right.level=level(c)

        else:
          Insert(c,pt.right,True)
      elif pt.level < level(c) :
        # pdb.set_trace()
        if father == False:
          t = LeafNode()
          t.timeRange=[c[0][1],c[len(c)-1][1]]
          t.key=c[0][1]
          t.data=c
          t.level=level(c)
          t.left = p
          p = t
        else:
          t = TreeNode()
          t.key= get_first_time(p)
          t.left = root
          t.right = p
          root = t

          p=LeafNode()
          p.timeRange=[c[0][1],c[len(c)-1][1]]
          p.key=c[0][1]
          p.data=c
          p.level=level(c)
      elif pt.level == level(c) :  # 000
        t = TreeNode()
        t.key= get_first_time(p)
        t.left = root
        t.right = p
        root = t

        p=LeafNode()
        p.timeRange=[c[0][1],c[len(c)-1][1]]
        p.key=c[0][1]
        p.data=c
        p.level=level(c)

def get_first_time(tree):
  if tree.left is  None:
    return tree.data[0][1]
  else: return get_first_time(tree.left)

def get_consumption_level(input_value, CONSUMPTION_RANGES):
  for level, (start, end) in enumerate(CONSUMPTION_RANGES): # Iterate through consumption ranges to find the level
    if start <= input_value <= end:
      return level+1
  return -1  

def level(data):
  if data is not None:
#     print(data)
    return get_consumption_level(data[0][0],CONSUMPTION_RANGES)
  else:
    return False

# 5. Search functions (time / consumption / hybrid)

# 5.1 Time Search
state=False

def searchByTime(tree,start,end):
  global axisNode,axisData,comparison

  axisNode+=1
  all_data =[]
  comparison+=1
  if isinstance(tree,TreeNode):
    comparison+=2
    if  end < tree.key :
      comparison+=1-1
      if tree.left is not None: all_data +=  searchByTime(tree.left,start,end)
    elif  tree.key <= start:
      comparison+=1
      if tree.right is not None: all_data +=  searchByTime(tree.right,start,end)
    else :
      comparison+=1
      if tree.left is not None: all_data +=  searchByTime(tree.left,start,end)
      comparison+=1
      if tree.right is not None: all_data +=  searchByTime(tree.right,start,end)
  else:
    comparison+=2
    if  end < tree.key :
      comparison+=1-1
      if tree.left is not None: all_data +=  searchByTime(tree.left,start,end)
    elif  tree.key <= start:
      comparison+=1
      if tree.timeRange[0]<=end and tree.timeRange[1]>=start :
        axisData+=1
        all_data += subclusterByTime(tree.data, start, end)
      comparison+=1
      if tree.right is not None and tree.timeRange[1] < end : all_data +=  searchByTime(tree.right,start,end)
    else :
      comparison+=1
      if tree.left is not None: all_data +=  searchByTime(tree.left,start,end)
      comparison+=1
      if tree.timeRange[0]<=end and tree.timeRange[1]>=start :
        axisData+=1
        all_data += subclusterByTime(tree.data, start, end)
      comparison+=1
      if tree.right is not None: all_data +=  searchByTime(tree.right,start,end)
  return all_data

def subclusterByTime(cluster, start, end):
    table = []

    for (data, time) in cluster:
        if start <= time <= end:
            table.append((data, time))
    return table

# 5.2 Consumption Search
# 1. find_intersecting_indices()
def find_intersecting_indices(minConsumption, maxConsumption, CONSUMPTION_RANGES):
    # Function to check intersection between two ranges
    def check_intersection(range1, range2):
        return max(range1[0], range2[0]) <= min(range1[1], range2[1])

    # Find the indices of the ranges that intersect with the min and max consumption, starting index from 1
    intersecting_indices = [
        i + 1 for i, r in enumerate(CONSUMPTION_RANGES) if check_intersection([minConsumption, maxConsumption], r)
    ]
    
    return intersecting_indices

# 2. subclusterByConsumption()
def subclusterByConsumption(cluster, min, max):  # Function to subcluster data points within a specified time range
    table = []  # Initialize an empty list to store subclustered data points
    for (data, time) in cluster: # Iterate through each data point in the cluster
        if min <= data <= max:  # Check if the data point's time falls within the specified range
            table.append((data, time))  # If it does, add the data point to the subcluster
    return table  # Return the subclustered data points within the specified time range

# 3. searchByConsumptionManyLevel()
def searchByConsumptionManyLevel(tree,levels,minConsumption,maxConsumption):
  all_data =[]
  
  if tree.left is not None:
    all_data +=  searchByConsumptionManyLevel(tree.left,levels,minConsumption,maxConsumption)
  if isinstance(tree,LeafNode):
    if tree.level in levels:
      all_data+= subclusterByConsumption(tree.data,minConsumption,maxConsumption)
  if tree.right is not None:
    all_data +=  searchByConsumptionManyLevel(tree.right,levels,minConsumption,maxConsumption)
  return all_data

# 4. searchByConsumptionOnLevel()
def searchByConsumptionOnLevel(tree,level,minConsumption,maxConsumption):
  all_data =[]
  if isinstance(tree,TreeNode):
    if tree.left is not None:
      all_data +=  searchByConsumptionOnLevel(tree.left,level,minConsumption,maxConsumption)
    if tree.right is not None:
      all_data +=  searchByConsumptionOnLevel(tree.right,level,minConsumption,maxConsumption)
  else:
    if tree.level > level :
      if tree.left is not None:
        all_data +=  searchByConsumptionOnLevel(tree.left,level,minConsumption,maxConsumption)
      if tree.right is not None:
        all_data +=  searchByConsumptionOnLevel(tree.right,level,minConsumption,maxConsumption)

    if tree.level == level:
      all_data+= subclusterByConsumption(tree.data,minConsumption,maxConsumption)
  return all_data

# 5. searchByConsumption()
def searchByConsumption(tree,minConsumption,maxConsumption):
    
    levels=find_intersecting_indices(minConsumption, maxConsumption, CONSUMPTION_RANGES)
    if len(levels)==1:
        return searchByConsumptionOnLevel(tree,levels[0],minConsumption,maxConsumption)
    else:
        return searchByConsumptionManyLevel(tree,levels,minConsumption,maxConsumption)

# 5.3 Hybrid Search
# 1. subclusterByTimeAndConsumptions()
def subclusterByTimeAndConsumptions(cluster, start, end,minConsumption,maxConsumption):

  table = []  # Initialize an empty list to store subclustered data points
  for (data, time) in cluster: # Iterate through each data point in the cluster
    if start <= time <= end and minConsumption <= data <= maxConsumption :
      table.append((data, time))  # If it does, add the data point to the subcluster
  return table  # Return the subclustered data points within the specified time range

# 2. searchByTimeAndConsumptionsWithLevles()
state=False
def searchByTimeAndConsumptionsWithLevles(tree,start,end,levels,minConsumption,maxConsumption):
  all_data =[]
  if isinstance(tree,TreeNode):
    if  end < tree.key :
      if tree.left is not None:
        all_data +=  searchByTimeAndConsumptionsWithLevles(tree.left,start,end,levels,minConsumption,maxConsumption)
    elif  tree.key <= start:
      if tree.right is not None:
        all_data +=  searchByTimeAndConsumptionsWithLevles(tree.right,start,end,levels,minConsumption,maxConsumption)
    else :
      if tree.left is not None:
        all_data +=  searchByTimeAndConsumptionsWithLevles(tree.left,start,end,levels,minConsumption,maxConsumption)
      if tree.right is not None:
        all_data +=  searchByTimeAndConsumptionsWithLevles(tree.right,start,end,levels,minConsumption,maxConsumption)

  else:
    if  end < tree.key :
      if tree.left is not None:
        all_data +=  searchByTimeAndConsumptionsWithLevles(tree.left,start,end,levels,minConsumption,maxConsumption)
    elif  tree.key <= start:
      if tree.timeRange[0]<=end and tree.timeRange[1]>=start  and tree.level in levels:
        all_data += subclusterByTimeAndConsumptions(tree.data, start, end,minConsumption,maxConsumption)
      if tree.right is not None and tree.timeRange[1] < end :
        all_data +=  searchByTimeAndConsumptionsWithLevles(tree.right,start,end,levels,minConsumption,maxConsumption)
    else :
      if tree.left is not None:
        all_data +=  searchByTimeAndConsumptionsWithLevles(tree.left,start,end,levels,minConsumption,maxConsumption)
      if tree.timeRange[0]<=end and tree.timeRange[1]>=start and tree.level in levels:
        all_data += subclusterByTimeAndConsumptions(tree.data, start, end,minConsumption,maxConsumption)
      if tree.right is not None:
        all_data +=  searchByTimeAndConsumptionsWithLevles(tree.right,start,end,levels,minConsumption,maxConsumption)

  return all_data

# 3. searchByTimeAndConsumptions()
def searchByTimeAndConsumptions(tree,start,end,minConsumption,maxConsumption):
    levels=find_intersecting_indices(minConsumption, maxConsumption, CONSUMPTION_RANGES)
    return searchByTimeAndConsumptionsWithLevles(tree,start,end,levels,minConsumption,maxConsumption)

def sizeof_tree(node):
    totalsite = 0
    if node is None:
        return 0
    elif isinstance(node, LeafNode):
        totalsite += (
            sys.getsizeof(node)
            + sizeof_tree(node.left)
            + sizeof_tree(node.right)
            + sys.getsizeof(node.key)
            + sys.getsizeof(node.data)
            + sys.getsizeof(node.timeRange)
            + sys.getsizeof(node.level)
        )
    elif isinstance(node, TreeNode):
        totalsite += (
            sys.getsizeof(node)
            + sizeof_tree(node.left)
            + sizeof_tree(node.right)
            + sys.getsizeof(node.key)
        )
    return totalsite

# ---------------- END of the authors' code; the wrapper below is ours ----------------
class TCBOriginal:

    def __init__(self, chunk_size=None, n=0, k=3):
        """Defaults = the authors' notebook settings. chunk_size None = whole dataset."""
        self.chunk_size = chunk_size
        self.n = n
        self.k = k
        self.tree = None
        self.auxiliary_tree = None

    def build(self, df: pd.DataFrame) -> float:
        global root, p
        global CONSUMPTION_RANGES, range_dict
        global axisNode, axisData, comparison
        t = time.perf_counter()
        root = None
        p = None
        range_dict = {}
        axisNode = 0
        axisData = 0
        comparison = 0
        dataframe = df.reset_index(drop=True).copy()
        chunk_size = self.chunk_size or len(dataframe)
        X_scaled, scaler = scale_consumption_data(dataframe)

        CONSUMPTION_RANGES, LEVEL_SEPARATORS = (
            calc_consumption_ranges(dataframe, X_scaled, self.k)
        )
        range_dict = {}
        final_result_data_groups, total_inserted = (
            process_data_in_chunks(
                dataframe,
                chunk_size,
                CONSUMPTION_RANGES,
                self.n,
                get_range_index
            )
        )

        for group in final_result_data_groups:
            Insert(group, p, False)
        self.tree = root
        self.auxiliary_tree = p
        self.scaler = scaler
        self.total_inserted = total_inserted
        return time.perf_counter() - t

    def query(self, t1=None, t2=None, c1=None, c2=None):
        results = []

        # Check that each range has both start and end values
        if (t1 is None) != (t2 is None):
            raise ValueError("Both t1 and t2 must be provided")

        if (c1 is None) != (c2 is None):
            raise ValueError("Both c1 and c2 must be provided")

        # At least one type of query condition is required
        if t1 is None and c1 is None:
            raise ValueError("At least one query range is required")

        # Search both tree parts
        trees = [self.tree, self.auxiliary_tree]

        for tree in trees:
            if tree is None:
                continue

            # Hybrid Search
            if t1 is not None and c1 is not None:
                results += searchByTimeAndConsumptions(
                    tree, t1, t2, c1, c2
                )

            # Time Search
            elif t1 is not None:
                results += searchByTime(tree, t1, t2)

            # Consumption Search
            else:
                results += searchByConsumption(tree, c1, c2)

        return results

    def memory_mb(self) -> float:
        total_bytes = (
            sizeof_tree(self.tree)
            + sizeof_tree(self.auxiliary_tree)
        )
        return total_bytes / (1024 * 1024)

    
    def query_docs(self, meter_id, t1=None, t2=None, c1=None, c2=None):
        """Adapter for the benchmark: the authors' search returns (kwh, ts) tuples;
        convert them to the {meter_id, ts, kwh} documents the other methods return."""
        return [{"meter_id": meter_id, "ts": pd.Timestamp(t).to_pydatetime(), "kwh": float(k)}
                for k, t in self.query(t1, t2, c1, c2)]