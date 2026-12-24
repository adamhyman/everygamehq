from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import scores


def team_json(id, name, logo, score):
    return {'id': id, 'name': name, 'logo': logo, 'score': score}


@api_view(['GET'])
def games(request):
    """Today's NBA games for NBA Live, and when they were last fetched (nba/scores.py)."""
    games, updated = scores.todays_games(request.user)
    if updated is None:
        return Response(
            {'error': "NBA scores aren't available right now. Try again in a few minutes."},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    return Response({
        'updated': updated,
        'games': [
            {
                'id': g.match_id,
                'start': g.start,
                'status': scores.status_of(g.description),
                'description': g.description,
                'home': team_json(g.home_team_id, g.home_name, g.home_logo, g.home_score),
                'away': team_json(g.away_team_id, g.away_name, g.away_logo, g.away_score),
            }
            for g in games
        ],
    })
