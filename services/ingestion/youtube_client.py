import os
import google.oauth2.credentials
import google_auth_oauthlib.flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from tenacity import retry, stop_after_attempt, wait_exponential

class YouTubeClient:
    def __init__(self, credentials_info):
        """
        credentials_info: dict containing 'token', 'refresh_token', 'token_uri', 'client_id', 'client_secret'
        """
        self.creds = google.oauth2.credentials.Credentials(
            token=credentials_info.get('access_token'),
            refresh_token=credentials_info.get('refresh_token'),
            token_uri="https://oauth2.googleapis.com/token",
            client_id=os.getenv('GOOGLE_CLIENT_ID'),
            client_secret=os.getenv('GOOGLE_CLIENT_SECRET'),
            scopes=['https://www.googleapis.com/auth/youtube.readonly', 'https://www.googleapis.com/auth/yt-analytics.readonly']
        )
        self.youtube = build('youtube', 'v3', credentials=self.creds)
        self.analytics = build('youtubeAnalytics', 'v2', credentials=self.creds)

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def get_channel_details(self, channel_id=None):
        request = self.youtube.channels().list(
            part="snippet,contentDetails,statistics",
            mine=(channel_id is None),
            id=channel_id
        )
        response = request.execute()
        return response['items'][0] if response['items'] else None

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def get_uploads_playlist_id(self, channel_id):
        channel = self.get_channel_details(channel_id)
        if channel:
            return channel['contentDetails']['relatedPlaylists']['uploads']
        return None

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def get_all_videos(self, playlist_id):
        videos = []
        next_page_token = None
        
        while True:
            request = self.youtube.playlistItems().list(
                part="snippet,contentDetails",
                playlistId=playlist_id,
                maxResults=50,
                pageToken=next_page_token
            )
            response = request.execute()
            
            for item in response['items']:
                video_id = item['contentDetails']['videoId']
                published_at = item['snippet']['publishedAt']
                title = item['snippet']['title']
                videos.append({
                    'video_id': video_id,
                    'title': title,
                    'published_at': published_at,
                    'metadata': item['snippet']
                })

            next_page_token = response.get('nextPageToken')
            if not next_page_token:
                break
        
        return videos

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def get_video_metrics(self, start_date, end_date):
        """
        Fetches daily metrics for ALL videos in the channel.
        Note: The API limits dimensions to ~500 rows per query usually, but 'day' dimension handles it differently.
        It's often better to query by 'video' if the channel is small, or just 'day' for channel-level.
        For per-video daily metrics, we usually need dimensions='day,video'.
        """
        request = self.analytics.reports().query(
            startDate=start_date,
            endDate=end_date,
            ids='channel==MINE',
            metrics='views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,likes,comments',
            dimensions='day,video',
            sort='day'
        )
        response = request.execute()
        return response.get('rows', []), response.get('columnHeaders', [])

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def search_channel(self, handle=None, channel_id=None):
        """
        Search for a channel publicly by handle or ID.
        """
        if channel_id:
            request = self.youtube.channels().list(
                part="snippet,contentDetails,statistics",
                id=channel_id
            )
        elif handle:
            request = self.youtube.channels().list(
                part="snippet,contentDetails,statistics",
                forHandle=handle
            )
        else:
            return None
            
        response = request.execute()
        return response['items'][0] if response.get('items') else None

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def get_latest_videos(self, playlist_id, limit=5):
        """
        Fetches only the latest N videos from a playlist.
        """
        request = self.youtube.playlistItems().list(
            part="snippet,contentDetails",
            playlistId=playlist_id,
            maxResults=limit
        )
        response = request.execute()
        
        videos = []
        for item in response.get('items', []):
            videos.append({
                'video_id': item['contentDetails']['videoId'],
                'title': item['snippet']['title'],
                'published_at': item['snippet']['publishedAt'],
                'metadata': item['snippet']
            })
        return videos

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def get_videos_public_stats(self, video_ids):
        """
        Fetches public statistics (viewCount, likeCount, commentCount) for a list of video IDs.
        """
        if not video_ids:
            return []
            
        request = self.youtube.videos().list(
            part="statistics",
            id=",".join(video_ids)
        )
        response = request.execute()
        return response.get('items', [])
