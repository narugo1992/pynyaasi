pynyaasi.client.client
========================================================

.. currentmodule:: pynyaasi.client.client

.. automodule:: pynyaasi.client.client


NyaaParseError
-----------------------------------------------------

.. autoclass:: NyaaParseError
    :members: __init__,__str__


NyaaFormatWarning
-----------------------------------------------------

.. autoclass:: NyaaFormatWarning
    :members: __init__,__str__


ListItem
-----------------------------------------------------

.. autoclass:: ListItem
    :members: datetime,datetime_utc,time,size,id,category,comments,title,url,torrent_download_url,magnet_url,size_raw,timestamp,seeders,leechers,downloads,is_trusted,is_remake,is_hidden,category_raw


ResourceItem
-----------------------------------------------------

.. autoclass:: ResourceItem
    :members: datetime,datetime_utc,time,size,id,category,title,information,torrent_download_url,magnet_url,size_raw,timestamp,seeders,leechers,downloads,is_trusted,is_remake,is_hidden,info_hash,submitter,submitter_url,description_md,directory_tree,category_raw,file_list_unavailable_reason


BaseClient
-----------------------------------------------------

.. autoclass:: BaseClient
    :members: __init__,session,iter_items_by_page,iter_items,get_resource,__endpoint__,__filter_class__,__default_filter__,__category_class__,__default_category__
