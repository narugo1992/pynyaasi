pynyaasi.client.client
========================================================

.. currentmodule:: pynyaasi.client.client

.. automodule:: pynyaasi.client.client


ListItem
-----------------------------------------------------

.. autoclass:: ListItem
    :members: datetime,time,size,id,category,comments,title,url,torrent_download_url,magnet_url,size_raw,timestamp,seeders,leechers,downloads,is_trusted,is_remake,is_batch


ResourceItem
-----------------------------------------------------

.. autoclass:: ResourceItem
    :members: datetime,time,size,id,category,title,information,torrent_download_url,magnet_url,size_raw,timestamp,seeders,leechers,downloads,is_trusted,is_remake,is_batch,info_hash,submitter,submitter_url,description_md,directory_tree


BaseClient
-----------------------------------------------------

.. autoclass:: BaseClient
    :members: __init__,iter_items_by_page,iter_items,get_resource,__endpoint__,__filter_class__,__default_filter__,__category_class__,__default_category__
