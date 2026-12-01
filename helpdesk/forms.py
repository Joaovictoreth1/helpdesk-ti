from django import forms

from .models import Comment, Ticket


class TicketForm(forms.ModelForm):
    class Meta:
        model = Ticket
        fields = ("title", "description", "sector", "category", "priority")
        widgets = {"description": forms.Textarea(attrs={"rows": 5})}


class TicketUpdateForm(forms.ModelForm):
    class Meta:
        model = Ticket
        fields = ("status", "assignee")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assignee"].queryset = self.fields["assignee"].queryset.filter(is_active=True)


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ("body",)
        widgets = {"body": forms.Textarea(attrs={"rows": 3, "placeholder": "Registre uma atualização..."})}
