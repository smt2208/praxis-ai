import React, { useState, useEffect, useRef } from 'react';
import { Check, Shield } from 'lucide-react';

export const ProfileSettingsTab = ({ user, onUpdateProfile }) => {
  const [profileForm, setProfileForm] = useState({
    fullName: user?.full_name || '',
    age: user?.age || '',
    profession: user?.profession || '',
    city: user?.city || '',
    state: user?.state || '',
    country: user?.country || '',
  });
  const [savingProfile, setSavingProfile] = useState(false);
  const [profileSuccess, setProfileSuccess] = useState(false);
  const successTimerRef = useRef(null);

  useEffect(() => {
    if (user) {
      setProfileForm({
        fullName: user.full_name || '',
        age: user.age || '',
        profession: user.profession || '',
        city: user.city || '',
        state: user.state || '',
        country: user.country || '',
      });
    }
  }, [user]);

  useEffect(() => {
    return () => {
      if (successTimerRef.current) {
        clearTimeout(successTimerRef.current);
      }
    };
  }, []);

  const handleChange = (e) => {
    const { name, value } = e.target;
    setProfileForm((prev) => ({ ...prev, [name]: value }));
  };

  const handleSaveProfile = async (e) => {
    e.preventDefault();
    setSavingProfile(true);
    setProfileSuccess(false);

    const payload = {
      full_name: profileForm.fullName.trim(),
      age: profileForm.age ? parseInt(profileForm.age, 10) : null,
      profession: profileForm.profession.trim(),
      city: profileForm.city.trim(),
      state: profileForm.state.trim(),
      country: profileForm.country.trim(),
    };

    const res = await onUpdateProfile(payload);
    setSavingProfile(false);

    if (res.success) {
      setProfileSuccess(true);
      if (successTimerRef.current) clearTimeout(successTimerRef.current);
      successTimerRef.current = setTimeout(() => {
        successTimerRef.current = null;
        setProfileSuccess(false);
      }, 3500);
    }
  };

  return (
    <div>
      <div className="settings-section-intro">
        <h3 className="settings-section-title">Personal Information</h3>
        <p className="settings-section-subtitle">
          Add your profile details to help Praxis tailor responses and context specifically to you.
        </p>
      </div>

      <form onSubmit={handleSaveProfile} className="settings-form">
        <div className="settings-form-row">
          <div className="input-group settings-col-2">
            <label className="input-label" htmlFor="settings-name">
              What should I call you?
            </label>
            <input
              id="settings-name"
              type="text"
              name="fullName"
              value={profileForm.fullName}
              onChange={handleChange}
              placeholder="e.g. Alex Johnson"
              className="input-field"
            />
          </div>

          <div className="input-group settings-col-1">
            <label className="input-label" htmlFor="settings-age">
              Age
            </label>
            <input
              id="settings-age"
              type="number"
              name="age"
              min="1"
              max="120"
              value={profileForm.age}
              onChange={handleChange}
              placeholder="e.g. 28"
              className="input-field"
            />
          </div>
        </div>

        <div className="input-group">
          <label className="input-label" htmlFor="settings-profession">
            Profession / Work
          </label>
          <input
            id="settings-profession"
            type="text"
            name="profession"
            value={profileForm.profession}
            onChange={handleChange}
            placeholder="e.g. Software Engineer, Researcher, Student"
            className="input-field"
          />
        </div>

        <div className="settings-form-row settings-form-row-tight">
          <div className="input-group settings-col-1">
            <label className="input-label" htmlFor="settings-city">
              City
            </label>
            <input
              id="settings-city"
              type="text"
              name="city"
              value={profileForm.city}
              onChange={handleChange}
              placeholder="e.g. San Francisco"
              className="input-field"
            />
          </div>

          <div className="input-group settings-col-1">
            <label className="input-label" htmlFor="settings-state">
              State
            </label>
            <input
              id="settings-state"
              type="text"
              name="state"
              value={profileForm.state}
              onChange={handleChange}
              placeholder="e.g. California"
              className="input-field"
            />
          </div>

          <div className="input-group settings-col-1">
            <label className="input-label" htmlFor="settings-country">
              Country
            </label>
            <input
              id="settings-country"
              type="text"
              name="country"
              value={profileForm.country}
              onChange={handleChange}
              placeholder="e.g. USA"
              className="input-field"
            />
          </div>
        </div>

        <div className="input-group">
          <label className="input-label" htmlFor="settings-email">
            Email Address
          </label>
          <div className="settings-email-wrap">
            <input
              id="settings-email"
              type="email"
              value={user?.email || ''}
              disabled
              className="input-field settings-email-input"
            />
            <Shield size={16} className="settings-email-shield" />
          </div>
        </div>

        <div className="settings-actions">
          <button
            type="submit"
            disabled={savingProfile}
            className={`settings-save-btn${profileSuccess ? ' saved' : ''}`}
          >
            {profileSuccess ? (
              <>
                <Check size={16} /> Saved
              </>
            ) : savingProfile ? (
              'Saving...'
            ) : (
              'Save Profile'
            )}
          </button>
        </div>
      </form>
    </div>
  );
};
