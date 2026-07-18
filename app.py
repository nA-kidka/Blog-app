import os
from datetime import datetime
from flask import Flask, render_template, redirect, url_for, flash, request, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    logout_user,
    login_required,
    current_user,
)
from flask_wtf import FlaskForm
from wtforms import (
    StringField,
    PasswordField,
    TextAreaField,
    SelectField,
    SubmitField,
)
from wtforms.validators import DataRequired, Length, Email, EqualTo, ValidationError
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-production")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///blog.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Пожалуйста, войдите для доступа к этой странице."


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


subscriptions = db.Table(
    "subscriptions",
    db.Column("follower_id", db.Integer, db.ForeignKey("user.id"), primary_key=True),
    db.Column("followed_id", db.Integer, db.ForeignKey("user.id"), primary_key=True),
)

post_tags = db.Table(
    "post_tags",
    db.Column("post_id", db.Integer, db.ForeignKey("post.id"), primary_key=True),
    db.Column("tag_id", db.Integer, db.ForeignKey("tag.id"), primary_key=True),
)


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    bio = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    posts = db.relationship("Post", backref="author", lazy="dynamic", cascade="all, delete-orphan")
    comments = db.relationship("Comment", backref="author", lazy="dynamic", cascade="all, delete-orphan")

    followed = db.relationship(
        "User",
        secondary=subscriptions,
        primaryjoin=(subscriptions.c.follower_id == id),
        secondaryjoin=(subscriptions.c.followed_id == id),
        backref=db.backref("followers", lazy="dynamic"),
        lazy="dynamic",
    )

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def is_following(self, user):
        return self.followed.filter(subscriptions.c.followed_id == user.id).count() > 0

    def follow(self, user):
        if not self.is_following(user):
            self.followed.append(user)
            db.session.commit()

    def unfollow(self, user):
        if self.is_following(user):
            self.followed.remove(user)
            db.session.commit()

    def followed_posts(self):
        followed_ids = [u.id for u in self.followed.all()]
        if followed_ids:
            return Post.query.filter(
                Post.user_id.in_(followed_ids), Post.visibility.in_(["public", "request_only"])
            ).order_by(Post.created_at.desc())
        return Post.query.filter(Post.id < 0)

    def __repr__(self):
        return f"<User {self.username}>"


class Tag(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False, index=True)

    posts = db.relationship("Post", secondary=post_tags, backref=db.backref("tags", lazy="dynamic"), lazy="dynamic")

    def __repr__(self):
        return f"<Tag {self.name}>"


class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, nullable=False)
    visibility = db.Column(db.String(20), nullable=False, default="public")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    comments = db.relationship("Comment", backref="post", lazy="dynamic", cascade="all, delete-orphan")
    access_requests = db.relationship("AccessRequest", backref="post", lazy="dynamic", cascade="all, delete-orphan")

    def tag_list(self):
        return [t.name for t in self.tags.all()]

    def set_tags(self, tag_names):
        self.tags = []
        for name in set(t.lower().strip() for t in tag_names if t.strip()):
            tag = Tag.query.filter_by(name=name).first()
            if not tag:
                tag = Tag(name=name)
                db.session.add(tag)
            self.tags.append(tag)

    def can_view(self, user):
        if self.visibility == "public":
            return True
        if self.visibility == "private" and self.author == user:
            return True
        if self.visibility == "request_only":
            if self.author == user:
                return True
            if user is not None and user.is_authenticated:
                req = AccessRequest.query.filter_by(
                    post_id=self.id, requester_id=user.id, status="approved"
                ).first()
                return req is not None
            return False
        return False

    def __repr__(self):
        return f"<Post {self.title}>"


class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    post_id = db.Column(db.Integer, db.ForeignKey("post.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    def __repr__(self):
        return f"<Comment by {self.user_id} on Post {self.post_id}>"


class AccessRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    status = db.Column(db.String(20), nullable=False, default="pending")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    post_id = db.Column(db.Integer, db.ForeignKey("post.id"), nullable=False)
    requester_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    requester = db.relationship("User")

    def __repr__(self):
        return f"<AccessRequest for Post {self.post_id} by User {self.requester_id}>"


class RegistrationForm(FlaskForm):
    username = StringField("Имя пользователя", validators=[DataRequired(), Length(min=3, max=80)])
    email = StringField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Пароль", validators=[DataRequired(), Length(min=6)])
    confirm_password = PasswordField(
        "Подтвердите пароль", validators=[DataRequired(), EqualTo("password", message="Пароли не совпадают.")]
    )
    submit = SubmitField("Зарегистрироваться")

    def validate_username(self, field):
        if User.query.filter_by(username=field.data).first():
            raise ValidationError("Это имя пользователя уже занято.")

    def validate_email(self, field):
        if User.query.filter_by(email=field.data).first():
            raise ValidationError("Этот email уже зарегистрирован.")


class LoginForm(FlaskForm):
    email = StringField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Пароль", validators=[DataRequired()])
    submit = SubmitField("Войти")


class PostForm(FlaskForm):
    title = StringField("Заголовок", validators=[DataRequired(), Length(max=200)])
    content = TextAreaField("Содержание", validators=[DataRequired()])
    visibility = SelectField(
        "Видимость",
        choices=[
            ("public", "Публичный"),
            ("private", "Приватный (только я)"),
            ("request_only", "Только по запросу"),
        ],
        default="public",
    )
    tags = StringField("Теги (через запятую)")
    submit = SubmitField("Опубликовать")


class CommentForm(FlaskForm):
    content = TextAreaField("Комментарий", validators=[DataRequired()])
    submit = SubmitField("Отправить")


@app.route("/")
def index():
    posts = Post.query.filter_by(visibility="public").order_by(Post.created_at.desc()).all()
    user_posts = []
    if current_user.is_authenticated:
        user_posts = current_user.followed_posts().all()
    return render_template("index.html", posts=posts, user_posts=user_posts)


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("index"))
    form = RegistrationForm()
    if form.validate_on_submit():
        user = User(username=form.username.data, email=form.email.data)
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()
        flash("Регистрация прошла успешно! Теперь вы можете войти.", "success")
        return redirect(url_for("login"))
    return render_template("register.html", form=form)


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("index"))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data).first()
        if user and user.check_password(form.password.data):
            login_user(user)
            flash("Вы успешно вошли в систему.", "success")
            next_page = request.args.get("next")
            return redirect(next_page) if next_page else redirect(url_for("index"))
        flash("Неверный email или пароль.", "danger")
    return render_template("login.html", form=form)


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Вы вышли из системы.", "info")
    return redirect(url_for("index"))


@app.route("/post/new", methods=["GET", "POST"])
@login_required
def create_post():
    form = PostForm()
    if form.validate_on_submit():
        post = Post(
            title=form.title.data,
            content=form.content.data,
            visibility=form.visibility.data,
            author=current_user,
        )
        db.session.add(post)
        db.session.flush()
        if form.tags.data:
            tag_names = [t.strip() for t in form.tags.data.split(",")]
            post.set_tags(tag_names)
        db.session.commit()
        flash("Пост опубликован!", "success")
        return redirect(url_for("view_post", post_id=post.id))
    return render_template("create_post.html", form=form, title="Новый пост")


@app.route("/post/<int:post_id>")
def view_post(post_id):
    post = db.session.get(Post, post_id)
    if not post:
        abort(404)
    if post.visibility == "private" and post.author != current_user:
        abort(403)
    if post.visibility == "request_only" and not post.can_view(current_user):
        has_request = False
        if current_user.is_authenticated:
            has_request = AccessRequest.query.filter_by(
                post_id=post.id, requester_id=current_user.id
            ).first() is not None
        return render_template("post_request.html", post=post, has_request=has_request)

    comment_form = CommentForm()
    comments = post.comments.order_by(Comment.created_at.desc()).all()
    return render_template("view_post.html", post=post, comment_form=comment_form, comments=comments)


@app.route("/post/<int:post_id>/edit", methods=["GET", "POST"])
@login_required
def edit_post(post_id):
    post = db.session.get(Post, post_id)
    if not post:
        abort(404)
    if post.author != current_user:
        abort(403)
    form = PostForm(obj=post)
    if request.method == "GET":
        form.tags.data = ", ".join(post.tag_list())
    if form.validate_on_submit():
        post.title = form.title.data
        post.content = form.content.data
        post.visibility = form.visibility.data
        if form.tags.data:
            tag_names = [t.strip() for t in form.tags.data.split(",")]
            post.set_tags(tag_names)
        else:
            post.tags = []
        db.session.commit()
        flash("Пост обновлён.", "success")
        return redirect(url_for("view_post", post_id=post.id))
    return render_template("create_post.html", form=form, title="Редактировать пост")


@app.route("/post/<int:post_id>/delete", methods=["POST"])
@login_required
def delete_post(post_id):
    post = db.session.get(Post, post_id)
    if not post:
        abort(404)
    if post.author != current_user:
        abort(403)
    db.session.delete(post)
    db.session.commit()
    flash("Пост удалён.", "info")
    return redirect(url_for("index"))


@app.route("/post/<int:post_id>/comment", methods=["POST"])
@login_required
def add_comment(post_id):
    post = db.session.get(Post, post_id)
    if not post:
        abort(404)
    if not post.can_view(current_user):
        abort(403)
    form = CommentForm()
    if form.validate_on_submit():
        comment = Comment(content=form.content.data, post=post, author=current_user)
        db.session.add(comment)
        db.session.commit()
        flash("Комментарий добавлен.", "success")
    return redirect(url_for("view_post", post_id=post.id))


@app.route("/post/<int:post_id>/request-access", methods=["POST"])
@login_required
def request_access(post_id):
    post = db.session.get(Post, post_id)
    if not post:
        abort(404)
    if post.author == current_user:
        flash("Это ваш собственный пост.", "info")
        return redirect(url_for("view_post", post_id=post.id))
    existing = AccessRequest.query.filter_by(post_id=post.id, requester_id=current_user.id).first()
    if existing:
        flash("Запрос уже отправлен.", "info")
    else:
        req = AccessRequest(post=post, requester_id=current_user.id)
        db.session.add(req)
        db.session.commit()
        flash("Запрос на доступ отправлен автору.", "success")
    return redirect(url_for("view_post", post_id=post.id))


@app.route("/post/<int:post_id>/approve/<int:request_id>", methods=["POST"])
@login_required
def approve_access(post_id, request_id):
    post = db.session.get(Post, post_id)
    if not post or post.author != current_user:
        abort(404)
    req = db.session.get(AccessRequest, request_id)
    if not req or req.post_id != post_id:
        abort(404)
    req.status = "approved"
    db.session.commit()
    flash("Доступ предоставлен.", "success")
    return redirect(url_for("view_post", post_id=post.id))


@app.route("/post/<int:post_id>/reject/<int:request_id>", methods=["POST"])
@login_required
def reject_access(post_id, request_id):
    post = db.session.get(Post, post_id)
    if not post or post.author != current_user:
        abort(404)
    req = db.session.get(AccessRequest, request_id)
    if not req or req.post_id != post_id:
        abort(404)
    req.status = "denied"
    db.session.commit()
    flash("Запрос отклонён.", "info")
    return redirect(url_for("view_post", post_id=post.id))


@app.route("/user/<username>")
def user_profile(username):
    user = User.query.filter_by(username=username).first_or_404()
    posts = (
        Post.query.filter_by(user_id=user.id)
        .filter(Post.visibility.in_(["public", "request_only"]))
        .order_by(Post.created_at.desc())
        .all()
    )
    is_following = False
    if current_user.is_authenticated and current_user != user:
        is_following = current_user.is_following(user)
    return render_template("user_profile.html", user=user, posts=posts, is_following=is_following)


@app.route("/user/<username>/follow", methods=["POST"])
@login_required
def follow_user(username):
    user = User.query.filter_by(username=username).first_or_404()
    if user == current_user:
        flash("Нельзя подписаться на самого себя.", "warning")
        return redirect(url_for("user_profile", username=username))
    current_user.follow(user)
    flash(f"Вы подписались на {user.username}.", "success")
    return redirect(url_for("user_profile", username=username))


@app.route("/user/<username>/unfollow", methods=["POST"])
@login_required
def unfollow_user(username):
    user = User.query.filter_by(username=username).first_or_404()
    current_user.unfollow(user)
    flash(f"Вы отписались от {user.username}.", "info")
    return redirect(url_for("user_profile", username=username))


@app.route("/tag/<tag_name>")
def posts_by_tag(tag_name):
    tag = Tag.query.filter_by(name=tag_name.lower()).first_or_404()
    posts = tag.posts.filter_by(visibility="public").order_by(Post.created_at.desc()).all()
    return render_template("tag_posts.html", tag=tag, posts=posts)


@app.route("/feed")
@login_required
def feed():
    posts = current_user.followed_posts().all()
    return render_template("feed.html", posts=posts)


@app.route("/requests")
@login_required
def manage_requests():
    post_ids = [p.id for p in current_user.posts.all()]
    requests = (
        AccessRequest.query.filter(AccessRequest.post_id.in_(post_ids))
        .filter_by(status="pending")
        .order_by(AccessRequest.created_at.desc())
        .all()
    )
    return render_template("manage_requests.html", requests=requests)


if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    port = int(os.environ.get("PORT", 3000))
    app.run(debug=True, port=port)
