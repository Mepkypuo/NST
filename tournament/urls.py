from django.urls import path
from . import views

app_name = 'tournament'

urlpatterns = [
    path('<int:tournament_id>/questions/<int:question_id>/image/',
         views.QuestionImageView.as_view(), name='question_image'),
    path('<int:tournament_id>/', views.TournamentView.as_view(), name='tournament'),
]