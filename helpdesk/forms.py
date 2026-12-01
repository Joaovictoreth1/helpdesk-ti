from django import forms

from .access import operators
from .attachments import validate_upload
from .models import Comment, Feedback, Ticket


class TicketForm(forms.ModelForm):
    attachment = forms.FileField(label="Anexo (opcional)", required=False, validators=[validate_upload])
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
        self.fields["assignee"].queryset = operators()


class CommentForm(forms.ModelForm):
    attachment = forms.FileField(label="Anexo (opcional)", required=False, validators=[validate_upload])
    def __init__(self, *args, operator=False, **kwargs):
        super().__init__(*args, **kwargs)
        if not operator:
            self.fields.pop("internal")

    class Meta:
        model = Comment
        fields = ("body", "internal")
        widgets = {"body": forms.Textarea(attrs={"rows": 3, "placeholder": "Registre uma atualização..."})}


class FeedbackForm(forms.ModelForm):
    class Meta:
        model = Feedback
        fields = ("score", "body")
        widgets = {"body": forms.Textarea(attrs={"rows": 3})}
