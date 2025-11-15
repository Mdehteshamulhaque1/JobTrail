import os, io, re
from flask import Flask, render_template, request, redirect, url_for, flash, session, send_file
from werkzeug.utils import secure_filename
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from models import db, User, Report
from analyzer import analyze_text_pair, get_top_keywords, suggest_improvements
from utils import extract_text_from_file_with_ocr, generate_pdf_report, send_email_with_attachment, load_dotenv_if_exists
from datetime import datetime

load_dotenv_if_exists()  # load .env if exists

def create_app():
    base = os.path.dirname(os.path.abspath(__file__))
    app = Flask(__name__, static_folder=os.path.join(base, 'static'), template_folder=os.path.join(base, 'templates'))
    app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'change_this_for_prod')
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(base, 'resume_fit.db')
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['UPLOAD_FOLDER'] = os.path.join(base, 'uploads')
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    db.init_app(app)

    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = 'login'

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    # Routes ---------------------------------------------------------
    @app.route('/')
    def root():
        if current_user.is_authenticated:
            return redirect(url_for('dashboard'))
        return redirect(url_for('login'))

    @app.route('/login', methods=['GET','POST'])
    def login():
        if request.method == 'POST':
            email = request.form.get('email','').strip().lower()
            pw = request.form.get('password','')
            user = User.query.filter_by(email=email).first()
            if user and user.check_password(pw):
                login_user(user)
                return redirect(url_for('dashboard'))
            flash('Invalid credentials', 'danger')
        return render_template('login.html')

    @app.route('/register', methods=['GET','POST'])
    def register():
        if request.method == 'POST':
            name = request.form.get('name','').strip()
            email = request.form.get('email','').strip().lower()
            pw = request.form.get('password','')
            if User.query.filter_by(email=email).first():
                flash('Email already registered', 'warning')
                return redirect(url_for('register'))
            u = User(name=name, email=email)
            u.set_password(pw)
            db.session.add(u); db.session.commit()
            login_user(u)
            return redirect(url_for('dashboard'))
        return render_template('register.html')

    @app.route('/logout')
    def logout():
        logout_user()
        return redirect(url_for('login'))

    @app.route('/dashboard')
    @login_required
    def dashboard():
        return render_template('dashboard.html', samples=None)

    @app.route('/analyze', methods=['POST'])
    @login_required
    def analyze():
        # get text from form or file
        resume_text = request.form.get('resume','').strip()
        jd_text = request.form.get('jd','').strip()

        rfile = request.files.get('resume_file')
        jfile = request.files.get('jd_file')

        if rfile and rfile.filename:
            path = os.path.join(app.config['UPLOAD_FOLDER'], secure_filename('resume_'+rfile.filename))
            rfile.save(path)
            resume_text = extract_text_from_file_with_ocr(path)

        if jfile and jfile.filename:
            path2 = os.path.join(app.config['UPLOAD_FOLDER'], secure_filename('jd_'+jfile.filename))
            jfile.save(path2)
            jd_text = extract_text_from_file_with_ocr(path2)

        # if still empty
        if not resume_text or not jd_text:
            flash('Please provide both resume text and job description (paste or upload files).', 'warning')
            return redirect(url_for('dashboard'))

        # analyze: returns score_percent (0..100), confidence (0..1), matching, missing, headline
        score_pct, confidence, matching, missing, headline = analyze_text_pair(resume_text, jd_text)

        suggestions = suggest_improvements(resume_text, jd_text, top_n=6)

        # store report in session for quick PDF/email
        report = {
            'score': score_pct,
            'confidence': confidence,
            'matching': matching,
            'missing': missing,
            'headline': headline,
            'resume_preview': resume_text[:2000],
            'jd_preview': jd_text[:2000],
            'created_at': datetime.utcnow().isoformat()
        }
        session['last_report'] = report

        return render_template('results.html', **report, suggestions=suggestions)

    @app.route('/save_report', methods=['POST'])
    @login_required
    def save_report():
        data = session.get('last_report')
        if not data:
            flash('No report to save.', 'warning'); return redirect(url_for('dashboard'))
        r = Report(user_id=current_user.id, score=data['score'], headline=data['headline'],
                   matching=','.join(data['matching']), missing=','.join(data['missing']),
                   resume_preview=data['resume_preview'], jd_preview=data['jd_preview'])
        db.session.add(r); db.session.commit()
        flash('Report saved', 'success')
        return redirect(url_for('reports'))

    @app.route('/reports')
    @login_required
    def reports():
        page = int(request.args.get('page', 1))
        per = 20
        q = Report.query.filter_by(user_id=current_user.id).order_by(Report.created_at.desc()).all()
        return render_template('reports.html', reports=q)

    @app.route('/download_pdf')
    @login_required
    def download_pdf():
        data = session.get('last_report')
        if not data:
            flash('No report available. Run analysis first.', 'warning'); return redirect(url_for('dashboard'))
        buffer = generate_pdf_report(data)
        return send_file(buffer, as_attachment=True, download_name='resume_fit_report.pdf', mimetype='application/pdf')

    @app.route('/email_report', methods=['POST'])
    @login_required
    def email_report():
        data = session.get('last_report')
        if not data:
            flash('No report to email', 'warning'); return redirect(url_for('dashboard'))
        recipient = request.form.get('email')
        buffer = generate_pdf_report(data)
        try:
            send_email_with_attachment(recipient, 'Resume Fit Report', 'Attached is the report.', buffer, filename='report.pdf')
            flash('Email sent', 'success')
        except Exception as e:
            flash(f'Email failed: {e}', 'danger')
        return redirect(url_for('dashboard'))

    return app

if __name__ == '__main__':
    app = create_app()
    with app.app_context():
        db.create_all()
    app.run(debug=True, port=5000)
