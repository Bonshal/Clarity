import time
import logging
from datetime import datetime, timedelta
from database import get_db_connection, execute_query
from youtube_client import YouTubeClient
import json

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def fetch_channels():
    """Fetch all channels that need syncing."""
    query = "SELECT * FROM channels;"
    return execute_query(query, fetch_all=True)

def fetch_competitors():
    """Fetch all competitors."""
    query = "SELECT * FROM competitors;"
    return execute_query(query, fetch_all=True)

def update_video_metadata(channel_id_db, youtube_client, channel_youtube_id):
    """Fetch and update video list for a channel."""
    logger.info(f"Fetching videos for channel {channel_youtube_id}")
    
    # 1. Get Uploads Playlist
    uploads_playlist_id = youtube_client.get_uploads_playlist_id(channel_youtube_id)
    if not uploads_playlist_id:
        logger.error(f"Could not find uploads playlist for {channel_youtube_id}")
        return

    # 2. Get All Videos
    videos = youtube_client.get_all_videos(uploads_playlist_id)
    logger.info(f"Found {len(videos)} videos for channel {channel_youtube_id}")

    # 3. Upsert into DB
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            for video in videos:
                cur.execute("""
                    INSERT INTO videos (channel_id, video_id, title, published_at, metadata)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (video_id) DO UPDATE SET
                        title = EXCLUDED.title,
                        metadata = EXCLUDED.metadata;
                """, (channel_id_db, video['video_id'], video['title'], video['published_at'], json.dumps(video['metadata'])))
        conn.commit()

def sync_daily_metrics(channel_id_db, youtube_client, channel_youtube_id, lookback_days=7):
    """Fetch daily metrics for the channel's videos."""
    logger.info(f"Syncing metrics for channel {channel_youtube_id}")
    
    end_date = datetime.now().strftime('%Y-%m-%d')
    start_date = (datetime.now() - timedelta(days=lookback_days)).strftime('%Y-%m-%d')

    # fetch metrics with dimensions day,video
    rows, headers = youtube_client.get_video_metrics(start_date, end_date)
    
    # Map headers to indices
    # e.g. ['day', 'video', 'views', ...]
    header_map = {h['name']: i for i, h in enumerate(headers)}
    
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            # Need to map video_id string to internal ID
            cur.execute("SELECT video_id, id FROM videos WHERE channel_id = %s", (channel_id_db,))
            video_map = {row[0]: row[1] for row in cur.fetchall()} # real_video_id -> db_id

            for row in rows:
                video_real_id = row[header_map['video']]
                if video_real_id not in video_map:
                    continue # Skip if video not found (race condition?)

                db_video_id = video_map[video_real_id]
                date_str = row[header_map['day']]
                
                views = row[header_map['views']]
                impressions = 0 
                if 'impressions' in header_map:
                    impressions = row[header_map['impressions']]

                ctr = 0.0
                if 'annotationClickThroughRate' in header_map:
                     ctr = row[header_map['annotationClickThroughRate']]
                if 'impressionsClickThroughRate' in header_map:
                    ctr = row[header_map['impressionsClickThroughRate']]

                avg_view_duration = row[header_map['averageViewDuration']] if 'averageViewDuration' in header_map else 0
                likes = row[header_map['likes']] if 'likes' in header_map else 0
                comments = row[header_map['comments']] if 'comments' in header_map else 0

                cur.execute("""
                    INSERT INTO video_metrics_daily 
                    (time, video_id, views, impressions, ctr, avg_view_duration, likes, comments)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (time, video_id) DO UPDATE SET
                        views = EXCLUDED.views,
                        impressions = EXCLUDED.impressions,
                        ctr = EXCLUDED.ctr,
                        avg_view_duration = EXCLUDED.avg_view_duration,
                        likes = EXCLUDED.likes,
                        comments = EXCLUDED.comments;
                """, (date_str, db_video_id, views, impressions, ctr, avg_view_duration, likes, comments))
        conn.commit()

def sync_competitors(client):
    """Sync latest stats for all competitors."""
    competitors = fetch_competitors()
    if not competitors:
        logger.info("No competitors found to sync.")
        return

    logger.info(f"Syncing {len(competitors)} competitors...")
    
    for comp in competitors:
        try:
            # 1. Get Latest 5 Videos
            uploads_id = client.get_uploads_playlist_id(comp['channel_id'])
            if not uploads_id:
                logger.warning(f"Could not find uploads for competitor {comp['title']}")
                continue
                
            videos = client.get_latest_videos(uploads_id, limit=5)
            logger.info(f"Fetched {len(videos)} videos for competitor {comp['title']}")
            
            video_ids = [v['video_id'] for v in videos]
            
            with get_db_connection() as conn:
                with conn.cursor() as cur:
                    # 2. Upsert Competitor Videos
                    for v in videos:
                        cur.execute("""
                            INSERT INTO competitor_videos (video_id, competitor_id, title, published_at)
                            VALUES (%s, %s, %s, %s)
                            ON CONFLICT (video_id) DO UPDATE SET title = EXCLUDED.title;
                        """, (v['video_id'], comp['id'], v['title'], v['published_at']))
                    conn.commit()
            
            # 3. Get Current Public Stats (Views, Likes, Comments)
            stats_list = client.get_videos_public_stats(video_ids)
            
            with get_db_connection() as conn:
                with conn.cursor() as cur:
                    for stat in stats_list:
                        vid = stat['id']
                        s = stat['statistics']
                        views = int(s.get('viewCount', 0))
                        likes = int(s.get('likeCount', 0))
                        comments = int(s.get('commentCount', 0))
                        
                        cur.execute("""
                            INSERT INTO competitor_snapshots (video_id, view_count, like_count, comment_count)
                            VALUES (%s, %s, %s, %s);
                        """, (vid, views, likes, comments))
                conn.commit()
                
        except Exception as e:
            logger.error(f"Error syncing competitor {comp['title']}: {e}")

def run_worker():
    logger.info("Starting Ingestion Worker...")
    while True:
        try:
            channels = fetch_channels()
            active_client = None
            
            if not channels:
                logger.info("No channels found. Sleeping for 60s...")
                time.sleep(60)
                continue

            for channel in channels:
                try:
                    # Decrypt tokens here in real app
                    creds = {
                        'access_token': channel['access_token'],
                        'refresh_token': channel['refresh_token']
                    }
                    client = YouTubeClient(creds)
                    active_client = client # Capture a valid client for competitor sync
                    
                    # 1. Update Video List
                    update_video_metadata(channel['id'], client, channel['channel_id'])
                    
                    # 2. Sync Metrics
                    sync_daily_metrics(channel['id'], client, channel['channel_id'])
                    
                    # Update last_synced_at
                    with get_db_connection() as conn:
                        with conn.cursor() as cur:
                            cur.execute("UPDATE channels SET last_synced_at = NOW() WHERE id = %s", (channel['id'],))
                        conn.commit()
                        
                except Exception as e:
                    logger.error(f"Error processing channel {channel.get('channel_id')}: {e}")
            
            # 3. Sync Competitors (once per cycle, using one valid client)
            if active_client:
                sync_competitors(active_client)
            
            logger.info("Cycle complete. Sleeping for 1 hour...")
            time.sleep(3600) # Run hourly
            
        except Exception as e:
            logger.error(f"Worker crashed: {e}")
            time.sleep(60)

if __name__ == "__main__":
    run_worker()
