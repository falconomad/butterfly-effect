import sys; sys.path.insert(0,'/tmp/kl')
from remote import R; import pyarrow.parquet as pq,time
for i in [0,45,80,91]:
    f=R(f'https://huggingface.co/datasets/alea-institute/kl3m-data-edgar-10-k/resolve/main/data/train-{i:05d}-of-00092.parquet')
    p=pq.ParquetFile(f); m=p.metadata; print(i,m.num_rows,m.num_row_groups,f.got)
    g=m.row_group(0)
    for c in range(g.num_columns):
        x=g.column(c); print('  ',x.path_in_schema,x.total_compressed_size,x.statistics and (str(x.statistics.min)[:40],str(x.statistics.max)[:40]))
    if i: print([str(m.row_group(k).column(6).statistics.min) for k in range(0,m.num_row_groups,max(1,m.num_row_groups//8))])
