# Don't Remove Credit @VJ_Bots
# Subscribe YouTube Channel For Amazing Bot @Tech_VJ
# Ask Doubt on telegram @KingVJ01

import re
import datetime
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError
from info import THEATRE_DB_URI, THEATRE_DB_NAME

_client = MongoClient(THEATRE_DB_URI)
_db = _client[THEATRE_DB_NAME]
_col = _db["theatre_prints"]

try:
    _col.create_index("file_id", unique=True)
except Exception as e:
    print(f"[TheatreDB] Index error: {e}")


async def save_theatre_print(file_id, file_name, file_size, movie, year):
    entry = {
        'file_id': file_id,
        'file_name': file_name,
        'file_size': file_size or 0,
        'movie': movie,
        'year': str(year) if year else "",
        'added': datetime.datetime.now(),
        'stale_alerted': False,
    }
    try:
        _col.insert_one(entry)
        return True
    except DuplicateKeyError:
        return False
    except Exception as e:
        print(f"[TheatreDB] Save error: {e}")
        return False


async def get_theatre_by_file_id(file_id):
    return _col.find_one({'file_id': file_id})


async def get_theatre_by_movie(movie):
    if not movie:
        return []
    regex = re.compile(re.escape(movie.strip()), re.IGNORECASE)
    return list(_col.find({'movie': regex}).sort('file_size', 1))


async def get_theatre_by_movie_year(movie, year=""):
    if not movie:
        return []
    regex = re.compile(re.escape(movie.strip()), re.IGNORECASE)
    q = {'movie': regex}
    if year:
        q['year'] = str(year)
    return list(_col.find(q).sort('file_size', 1))


async def get_all_theatre_prints():
    return list(_col.find({}))


async def get_all_movies():
    return _col.distinct('movie')


async def remove_theatre_print(file_id):
    result = _col.delete_one({'file_id': file_id})
    return result.deleted_count > 0


async def get_stale_entries(days=45):
    cutoff = datetime.datetime.now() - datetime.timedelta(days=days)
    return list(_col.find({'added': {'$lt': cutoff}, 'stale_alerted': {'$ne': True}}))


async def mark_stale_alerted(file_id):
    _col.update_one({'file_id': file_id}, {'$set': {'stale_alerted': True}})


async def is_movie_registered(movie, year=""):
    if not movie:
        return False
    regex = re.compile(re.escape(movie.strip()), re.IGNORECASE)
    q = {'movie': regex}
    if year:
        q['year'] = str(year)
    return _col.count_documents(q) > 0


async def count_entries():
    return _col.count_documents({})
